#!/usr/bin/env python3
"""Swarm Phase 1 (MC 26.4) high-severity runtime hazard patcher (`#280`).

Deterministic, idempotent `--apply` / `--check` script for MC 26.4 / NeoForge 26.4.0.32-beta.
Preserves original `ZipEntry` compression (`STORED` + exact CRC32 + size on `STORED`,
directory, and nested `.jar` entries), uses `COMPUTE_MAXS` with explicit `FrameNode`s,
and atomically replaces jars with temporary-file cleanup.

Defects fixed (from `#267` / `deep_mc264_hazards.md`):
  1. `TinkersConstruct-26.4-3.12.1-port.11.jar`:
     - `ToolEvents.livingHurt(LivingIncomingDamageEvent):311` (`pc 249`):
       When an empty-handed non-player mob wearing a Tinkers' chestplate
       (`#tconstruct:modifiable/melee/unarmed`) attacks, bytecode loaded `aload_1`
       (`entity`, the victim) instead of `aload 8` (`living`, the attacker) before
       calling `LivingEntity.getAttributeValue(Attributes.ATTACK_DAMAGE)`, throwing
       `IllegalArgumentException` when hitting passive mobs/villagers lacking
       `minecraft:attack_damage` (and subtracting the victim's damage otherwise).
       Switch `aload_1` -> `aload 8` and route through `oalgo$safeGetAttributeValue`.
     - `ToolAttackContext.<init>` (9-arg constructor, `pc 11-18`) and
       `ToolAttackContext$Builder.applyAttributes()` (`pc 1-8`):
       Route unguarded `attacker.getAttributeValue(Attributes.ATTACK_DAMAGE)` reads
       through `oalgo$safeGetAttributeValue`, returning `0.0d` when the attacker
       (or its `AttributeMap`) is `null` or does not define `ATTACK_DAMAGE`.

  2. `Applied-Mekanistics-1.6.0+26.4.jar`:
     - `AppliedMekanisticsClient.initialize(IEventBus)`:
       `AMMenus.PORTABLE_CHEMICAL_CELL_TYPE` (`appmek:portable_chemical_cell`) is
       registered to `Registries.MENU` for all 5 Portable Chemical Cells (`1k-256k`),
       and `assets/ae2/screens/terminals/portable_chemical_cell.json` is already
       bundled in the jar, but no client `MenuScreen` was registered in
       `ClientRegistries.MENU_SCREEN`. Attach a `RegisterEvent.class` listener on
       the mod bus inside `AppliedMekanisticsClient.initialize` (already gated by
       `FMLEnvironment.getDist() == Dist.CLIENT`) registering
       `AMMenus.PORTABLE_CHEMICAL_CELL_TYPE` via `appeng.client.InitScreens.register`
       with `MEStorageScreen::new` and `"/screens/terminals/portable_chemical_cell.json"`.

Usage:
    python port/tools/patch_swarm_p1_hazards_26_4.py --apply <mods_dir> [--asm-dir <path>]
    python port/tools/patch_swarm_p1_hazards_26_4.py --check <mods_dir> [--asm-dir <path>]
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


def _default_client_root() -> Path:
    local_app_data = os.environ.get("LOCALAPPDATA")
    base = Path(local_app_data) if local_app_data else (Path.home() / "AppData" / "Local")
    return base / "OalgoCraft" / "_client"


def _find_java() -> str:
    candidates: list[Path] = [
        _default_client_root() / "runtime" / "java-25" / "bin" / "java.exe",
    ]
    java_home = os.environ.get("JAVA_HOME")
    if java_home:
        candidates.append(Path(java_home) / "bin" / ("java.exe" if os.name == "nt" else "java"))
    for pf_var in ("ProgramFiles", "ProgramW6432"):
        pf = os.environ.get(pf_var)
        if pf:
            adoptium = Path(pf) / "Eclipse Adoptium"
            if adoptium.is_dir():
                for jdk in sorted(adoptium.glob("jdk-21*"), reverse=True):
                    candidates.append(jdk / "bin" / "java.exe")
                for jdk in sorted(adoptium.glob("jdk-25*"), reverse=True):
                    candidates.append(jdk / "bin" / "java.exe")
    for cand in candidates:
        if cand.is_file():
            return str(cand)
    return shutil.which("java") or "java"


def _find_javac() -> str:
    candidates: list[Path] = []
    java_home = os.environ.get("JAVA_HOME")
    if java_home:
        candidates.append(Path(java_home) / "bin" / ("javac.exe" if os.name == "nt" else "javac"))
    for pf_var in ("ProgramFiles", "ProgramW6432"):
        pf = os.environ.get(pf_var)
        if pf:
            adoptium = Path(pf) / "Eclipse Adoptium"
            if adoptium.is_dir():
                for jdk in sorted(adoptium.glob("jdk-21*"), reverse=True):
                    candidates.append(jdk / "bin" / "javac.exe")
                for jdk in sorted(adoptium.glob("jdk-*"), reverse=True):
                    candidates.append(jdk / "bin" / "javac.exe")
    for cand in candidates:
        if cand.is_file():
            return str(cand)
    return shutil.which("javac") or "javac"


def _find_asm_jars(asm_dir: str | None) -> list[Path]:
    roots: list[Path] = []
    if asm_dir:
        roots.append(Path(asm_dir))
    else:
        roots.append(_default_client_root() / "libraries" / "org" / "ow2" / "asm")
    for root in roots:
        if not root.exists():
            continue
        jars = sorted(
            p for p in root.rglob("*.jar") if "-sources" not in p.name and "-javadoc" not in p.name
        )
        if jars:
            return jars
    raise FileNotFoundError(f"No OW2 ASM jars found under: {roots}")


JAVA_PATCHER_SOURCE = r"""
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.util.CheckClassAdapter;

import java.io.*;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;

public final class SwarmP1HazardsPatcher {
    private static final long FIXED_ENTRY_TIME_MS = 1735689600000L; // 2025-01-01T00:00:00Z

    private static final String TCON_JAR = "TinkersConstruct-26.4-3.12.1-port.11.jar";
    private static final String TOOL_EVENTS = "slimeknights/tconstruct/tools/logic/ToolEvents";
    private static final String TOOL_EVENTS_ENTRY = TOOL_EVENTS + ".class";
    private static final String LIVING_HURT_DESC =
            "(Lnet/neoforged/neoforge/event/entity/living/LivingIncomingDamageEvent;)V";

    private static final String TAC = "slimeknights/tconstruct/library/tools/context/ToolAttackContext";
    private static final String TAC_ENTRY = TAC + ".class";
    private static final String TAC_INIT9_DESC =
            "(Lnet/minecraft/world/entity/LivingEntity;"
            + "Lnet/minecraft/world/entity/player/Player;"
            + "Lnet/minecraft/world/InteractionHand;"
            + "Lnet/minecraft/world/entity/EquipmentSlot;"
            + "Lnet/minecraft/world/entity/Entity;"
            + "Lnet/minecraft/world/entity/LivingEntity;ZFZ)V";

    private static final String TAC_BUILDER = TAC + "$Builder";
    private static final String TAC_BUILDER_ENTRY = TAC_BUILDER + ".class";
    private static final String APPLY_ATTRS_DESC = "()L" + TAC_BUILDER + ";";

    private static final String LIVING_ENTITY = "net/minecraft/world/entity/LivingEntity";
    private static final String HOLDER = "net/minecraft/core/Holder";
    private static final String HOLDER_DESC = "L" + HOLDER + ";";
    private static final String ATTRIBUTES = "net/minecraft/world/entity/ai/attributes/Attributes";
    private static final String ATTR_MAP = "net/minecraft/world/entity/ai/attributes/AttributeMap";
    private static final String GET_ATTR_VAL_DESC = "(" + HOLDER_DESC + ")D";

    private static final String SAFE_ATTR = "oalgo$safeGetAttributeValue";
    private static final String SAFE_ATTR_DESC = "(L" + LIVING_ENTITY + ";" + HOLDER_DESC + ")D";

    private static final String APPMEK_JAR = "Applied-Mekanistics-1.6.0+26.4.jar";
    private static final String AM_CLIENT = "me/ramidzkh/mekae2/AppliedMekanisticsClient";
    private static final String AM_CLIENT_ENTRY = AM_CLIENT + ".class";
    private static final String AM_MENUS = "me/ramidzkh/mekae2/AMMenus";
    private static final String AM_STYLE_PATH = "/screens/terminals/portable_chemical_cell.json";
    private static final String AM_STYLE_ENTRY = "assets/ae2/screens/terminals/portable_chemical_cell.json";

    private static final String EVENT_BUS = "net/neoforged/bus/api/IEventBus";
    private static final String REGISTER_EVENT = "net/neoforged/neoforge/registries/RegisterEvent";
    private static final String REGISTER_HELPER = REGISTER_EVENT + "$RegisterHelper";
    private static final String CLIENT_REGISTRIES = "net/minecraft/client/core/registries/ClientRegistries";
    private static final String BUILTIN_REGISTRIES = "net/minecraft/core/registries/BuiltInRegistries";
    private static final String REGISTRY = "net/minecraft/core/Registry";
    private static final String RESOURCE_KEY = "net/minecraft/resources/ResourceKey";
    private static final String IDENTIFIER = "net/minecraft/resources/Identifier";
    private static final String MENU_TYPE = "net/minecraft/world/inventory/MenuType";
    private static final String ABSTRACT_MENU = "net/minecraft/world/inventory/AbstractContainerMenu";
    private static final String INVENTORY = "net/minecraft/world/entity/player/Inventory";
    private static final String COMPONENT = "net/minecraft/network/chat/Component";
    private static final String SCREEN = "net/minecraft/client/gui/screens/Screen";
    private static final String SCREEN_CTOR = "net/minecraft/client/gui/screens/MenuScreens$ScreenConstructor";
    private static final String INIT_SCREENS = "appeng/client/InitScreens";
    private static final String SCREEN_REGISTRAR = INIT_SCREENS + "$ScreenRegistrar";
    private static final String STYLED_FACTORY = INIT_SCREENS + "$StyledScreenFactory";
    private static final String SCREEN_STYLE = "appeng/client/gui/style/ScreenStyle";
    private static final String ME_STORAGE_MENU = "appeng/menu/me/common/MEStorageMenu";
    private static final String ME_STORAGE_SCREEN = "appeng/client/gui/me/common/MEStorageScreen";

    private static final String AM_REG_SCREENS = "oalgo$registerScreens";
    private static final String AM_REG_SCREENS_DESC = "(L" + REGISTER_EVENT + ";)V";
    private static final String AM_REG_MENU_SCREENS = "oalgo$registerMenuScreens";
    private static final String AM_REG_MENU_SCREENS_DESC = "(L" + REGISTER_HELPER + ";)V";
    private static final String AM_BIND_SCREEN = "oalgo$bindScreen";
    private static final String AM_BIND_SCREEN_DESC =
            "(L" + REGISTER_HELPER + ";L" + MENU_TYPE + ";L" + SCREEN_CTOR + ";)V";
    private static final String AM_CREATE_SCREEN = "oalgo$createPortableCellScreen";
    private static final String AM_CREATE_SCREEN_DESC =
            "(L" + ME_STORAGE_MENU + ";L" + INVENTORY + ";L" + COMPONENT + ";L" + SCREEN_STYLE
            + ";)L" + ME_STORAGE_SCREEN + ";";

    private static final Handle LMF_HANDLE = new Handle(
            Opcodes.H_INVOKESTATIC,
            "java/lang/invoke/LambdaMetafactory",
            "metafactory",
            "(Ljava/lang/invoke/MethodHandles$Lookup;Ljava/lang/String;Ljava/lang/invoke/MethodType;"
            + "Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodHandle;Ljava/lang/invoke/MethodType;)"
            + "Ljava/lang/invoke/CallSite;",
            false
    );

    public static void main(String[] args) throws Exception {
        if (args.length != 2 || (!"apply".equals(args[0]) && !"check".equals(args[0]))) {
            System.err.println("Usage: SwarmP1HazardsPatcher <apply|check> <mods_dir>");
            System.exit(2);
            return;
        }
        boolean apply = "apply".equals(args[0]);
        Path modsDir = Paths.get(args[1]);
        if (!Files.isDirectory(modsDir)) {
            System.err.println("ERROR: mods directory not found: " + modsDir);
            System.exit(2);
            return;
        }

        int pending = 0;
        int patched = 0;

        int r1 = handleTinkersConstruct(modsDir.resolve(TCON_JAR), apply);
        if (r1 == 1) {
            if (apply) patched++; else pending++;
        }
        int r2 = handleAppliedMekanistics(modsDir.resolve(APPMEK_JAR), apply);
        if (r2 == 1) {
            if (apply) patched++; else pending++;
        }

        if (apply) {
            System.out.println("SUMMARY apply: patched_jars=" + patched + " (2 target jars)");
            System.exit(0);
        } else if (pending == 0) {
            System.out.println("SUMMARY check: OK (2/2 jars verified clean)");
            System.exit(0);
        } else {
            System.out.println("SUMMARY check: PENDING jars=" + pending);
            System.exit(1);
        }
    }

    // -------------------------------------------------------------------------
    // 1. TinkersConstruct: ToolEvents.livingHurt + ToolAttackContext + Builder
    // -------------------------------------------------------------------------
    private static int handleTinkersConstruct(Path jarPath, boolean apply) throws IOException {
        if (!Files.isRegularFile(jarPath)) {
            throw new FileNotFoundException("Missing required jar: " + jarPath);
        }
        byte[] teOrig, tacOrig, builderOrig;
        try (ZipFile zf = new ZipFile(jarPath.toFile())) {
            teOrig = readEntry(zf, TOOL_EVENTS_ENTRY);
            tacOrig = readEntry(zf, TAC_ENTRY);
            builderOrig = readEntry(zf, TAC_BUILDER_ENTRY);
        }

        Map<String, byte[]> updates = new LinkedHashMap<>();
        List<String> notes = new ArrayList<>();

        byte[] teNew = patchToolEvents(teOrig, notes);
        if (teNew != null) updates.put(TOOL_EVENTS_ENTRY, teNew);

        byte[] tacNew = patchToolAttackContext(tacOrig, notes);
        if (tacNew != null) updates.put(TAC_ENTRY, tacNew);

        byte[] builderNew = patchToolAttackContextBuilder(builderOrig, notes);
        if (builderNew != null) updates.put(TAC_BUILDER_ENTRY, builderNew);

        if (updates.isEmpty()) {
            System.out.println("OK " + TCON_JAR + " (ToolEvents + ToolAttackContext + Builder already patched)");
            return 0;
        }
        if (apply) {
            rewriteJar(jarPath, updates);
            System.out.println("PATCHED " + TCON_JAR + " (" + updates.size() + " classes): " + String.join(", ", notes));
        } else {
            System.out.println("PENDING " + TCON_JAR + " (" + updates.size() + " classes): " + String.join(", ", notes));
        }
        return 1;
    }

    private static byte[] patchToolEvents(byte[] orig, List<String> notes) {
        ClassNode cn = readClass(orig);
        boolean changed = false;
        if (ensureSafeAttrHelper(cn)) {
            changed = true;
            notes.add("ToolEvents+helper");
        }
        MethodNode mn = requireMethod(cn, "livingHurt", LIVING_HURT_DESC, TOOL_EVENTS);
        int patchedSites = 0;
        int alreadySites = 0;
        AbstractInsnNode[] insns = mn.instructions.toArray();
        for (AbstractInsnNode insn : insns) {
            if (!(insn instanceof FieldInsnNode fin) || fin.getOpcode() != Opcodes.GETSTATIC) continue;
            if (!ATTRIBUTES.equals(fin.owner) || !"ATTACK_DAMAGE".equals(fin.name) || !HOLDER_DESC.equals(fin.desc)) continue;
            AbstractInsnNode prev = prevRealInsn(fin);
            AbstractInsnNode next = nextRealInsn(fin);
            if (prev instanceof VarInsnNode vin && vin.getOpcode() == Opcodes.ALOAD && vin.var == 1
                    && next instanceof MethodInsnNode min && min.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && LIVING_ENTITY.equals(min.owner) && "getAttributeValue".equals(min.name)
                    && GET_ATTR_VAL_DESC.equals(min.desc)) {
                // Verify we are inside the #tconstruct:unarmed chestplate branch
                if (!hasFieldNearby(fin, 12, "slimeknights/tconstruct/common/TinkerTags$Items", "UNARMED")) {
                    throw new IllegalStateException("Unexpected ATTACK_DAMAGE site outside UNARMED branch in ToolEvents.livingHurt");
                }
                vin.var = 8; // attacker (`living`) instead of victim (`entity`)
                min.setOpcode(Opcodes.INVOKESTATIC);
                min.owner = TOOL_EVENTS;
                min.name = SAFE_ATTR;
                min.desc = SAFE_ATTR_DESC;
                min.itf = false;
                patchedSites++;
                changed = true;
            } else if (prev instanceof VarInsnNode vin && vin.getOpcode() == Opcodes.ALOAD && vin.var == 8
                    && next instanceof MethodInsnNode min && min.getOpcode() == Opcodes.INVOKESTATIC
                    && TOOL_EVENTS.equals(min.owner) && SAFE_ATTR.equals(min.name)
                    && SAFE_ATTR_DESC.equals(min.desc)) {
                alreadySites++;
            } else {
                throw new IllegalStateException("Unexpected ATTACK_DAMAGE pattern in ToolEvents.livingHurt");
            }
        }
        if (patchedSites + alreadySites != 1) {
            throw new IllegalStateException("Expected 1 ATTACK_DAMAGE site in ToolEvents.livingHurt, found " + (patchedSites + alreadySites));
        }
        if (patchedSites > 0) {
            notes.add("livingHurt:aload1->aload8+safeAttr");
        }
        if (!changed) return null;
        byte[] out = writeClass(cn);
        verifyClassBytes(out, TOOL_EVENTS);
        return out;
    }

    private static byte[] patchToolAttackContext(byte[] orig, List<String> notes) {
        ClassNode cn = readClass(orig);
        boolean changed = false;
        if (ensureSafeAttrHelper(cn)) {
            changed = true;
            notes.add("ToolAttackContext+helper");
        }
        MethodNode mn = requireMethod(cn, "<init>", TAC_INIT9_DESC, TAC);
        int patchedSites = 0;
        int alreadySites = 0;
        for (AbstractInsnNode insn : mn.instructions.toArray()) {
            if (!(insn instanceof FieldInsnNode fin) || fin.getOpcode() != Opcodes.GETSTATIC) continue;
            if (!ATTRIBUTES.equals(fin.owner) || !"ATTACK_DAMAGE".equals(fin.name) || !HOLDER_DESC.equals(fin.desc)) continue;
            AbstractInsnNode prev = prevRealInsn(fin);
            AbstractInsnNode next = nextRealInsn(fin);
            if (!(prev instanceof VarInsnNode vin && vin.getOpcode() == Opcodes.ALOAD && vin.var == 1)) {
                throw new IllegalStateException("Expected ALOAD 1 before ATTACK_DAMAGE in ToolAttackContext.<init>");
            }
            if (next instanceof MethodInsnNode min && min.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && LIVING_ENTITY.equals(min.owner) && "getAttributeValue".equals(min.name)
                    && GET_ATTR_VAL_DESC.equals(min.desc)) {
                min.setOpcode(Opcodes.INVOKESTATIC);
                min.owner = TAC;
                min.name = SAFE_ATTR;
                min.desc = SAFE_ATTR_DESC;
                min.itf = false;
                patchedSites++;
                changed = true;
            } else if (next instanceof MethodInsnNode min && min.getOpcode() == Opcodes.INVOKESTATIC
                    && TAC.equals(min.owner) && SAFE_ATTR.equals(min.name)
                    && SAFE_ATTR_DESC.equals(min.desc)) {
                alreadySites++;
            } else {
                throw new IllegalStateException("Unexpected ATTACK_DAMAGE pattern in ToolAttackContext.<init>");
            }
        }
        if (patchedSites + alreadySites != 1) {
            throw new IllegalStateException("Expected 1 ATTACK_DAMAGE site in ToolAttackContext.<init>, found " + (patchedSites + alreadySites));
        }
        if (patchedSites > 0) {
            notes.add("TAC.<init>:safeAttr");
        }
        if (!changed) return null;
        byte[] out = writeClass(cn);
        verifyClassBytes(out, TAC);
        return out;
    }

    private static byte[] patchToolAttackContextBuilder(byte[] orig, List<String> notes) {
        ClassNode cn = readClass(orig);
        boolean changed = false;
        if (ensureSafeAttrHelper(cn)) {
            changed = true;
            notes.add("TAC$Builder+helper");
        }
        MethodNode mn = requireMethod(cn, "applyAttributes", APPLY_ATTRS_DESC, TAC_BUILDER);
        int patchedSites = 0;
        int alreadySites = 0;
        for (AbstractInsnNode insn : mn.instructions.toArray()) {
            if (!(insn instanceof FieldInsnNode fin) || fin.getOpcode() != Opcodes.GETSTATIC) continue;
            if (!ATTRIBUTES.equals(fin.owner) || !"ATTACK_DAMAGE".equals(fin.name) || !HOLDER_DESC.equals(fin.desc)) continue;
            AbstractInsnNode prev = prevRealInsn(fin);
            AbstractInsnNode next = nextRealInsn(fin);
            if (!(prev instanceof FieldInsnNode pfin && pfin.getOpcode() == Opcodes.GETFIELD
                    && "attacker".equals(pfin.name))) {
                throw new IllegalStateException("Expected GETFIELD attacker before ATTACK_DAMAGE in TAC$Builder.applyAttributes");
            }
            if (next instanceof MethodInsnNode min && min.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && LIVING_ENTITY.equals(min.owner) && "getAttributeValue".equals(min.name)
                    && GET_ATTR_VAL_DESC.equals(min.desc)) {
                min.setOpcode(Opcodes.INVOKESTATIC);
                min.owner = TAC_BUILDER;
                min.name = SAFE_ATTR;
                min.desc = SAFE_ATTR_DESC;
                min.itf = false;
                patchedSites++;
                changed = true;
            } else if (next instanceof MethodInsnNode min && min.getOpcode() == Opcodes.INVOKESTATIC
                    && TAC_BUILDER.equals(min.owner) && SAFE_ATTR.equals(min.name)
                    && SAFE_ATTR_DESC.equals(min.desc)) {
                alreadySites++;
            } else {
                throw new IllegalStateException("Unexpected ATTACK_DAMAGE pattern in TAC$Builder.applyAttributes");
            }
        }
        if (patchedSites + alreadySites != 1) {
            throw new IllegalStateException("Expected 1 ATTACK_DAMAGE site in TAC$Builder.applyAttributes, found " + (patchedSites + alreadySites));
        }
        if (patchedSites > 0) {
            notes.add("TAC$Builder.applyAttributes:safeAttr");
        }
        if (!changed) return null;
        byte[] out = writeClass(cn);
        verifyClassBytes(out, TAC_BUILDER);
        return out;
    }

    private static boolean ensureSafeAttrHelper(ClassNode cn) {
        if (findMethod(cn, SAFE_ATTR, SAFE_ATTR_DESC) != null) {
            return false;
        }
        // private static synthetic double oalgo$safeGetAttributeValue(LivingEntity entity, Holder attr) {
        //     if (entity == null) return 0.0;
        //     AttributeMap map = entity.getAttributes();
        //     if (map == null || !map.hasAttribute(attr)) return 0.0;
        //     return entity.getAttributeValue(attr);
        // }
        MethodNode helper = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                SAFE_ATTR, SAFE_ATTR_DESC, null, null);
        LabelNode lZero = new LabelNode();
        InsnList il = helper.instructions;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lZero));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LIVING_ENTITY, "getAttributes", "()L" + ATTR_MAP + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lZero));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ATTR_MAP, "hasAttribute", "(" + HOLDER_DESC + ")Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lZero));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LIVING_ENTITY, "getAttributeValue", GET_ATTR_VAL_DESC, false));
        il.add(new InsnNode(Opcodes.DRETURN));
        il.add(lZero);
        il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        il.add(new InsnNode(Opcodes.DCONST_0));
        il.add(new InsnNode(Opcodes.DRETURN));
        helper.maxStack = 2;
        helper.maxLocals = 3;
        cn.methods.add(helper);
        return true;
    }

    // -------------------------------------------------------------------------
    // 2. Applied-Mekanistics: register appmek:portable_chemical_cell MenuScreen
    // -------------------------------------------------------------------------
    private static int handleAppliedMekanistics(Path jarPath, boolean apply) throws IOException {
        if (!Files.isRegularFile(jarPath)) {
            throw new FileNotFoundException("Missing required jar: " + jarPath);
        }
        byte[] orig;
        try (ZipFile zf = new ZipFile(jarPath.toFile())) {
            orig = readEntry(zf, AM_CLIENT_ENTRY);
            if (zf.getEntry(AM_STYLE_ENTRY) == null) {
                throw new FileNotFoundException("Missing bundled screen style: " + AM_STYLE_ENTRY + " in " + APPMEK_JAR);
            }
        }

        ClassNode cn = readClass(orig);
        List<String> notes = new ArrayList<>();
        boolean changed = false;

        if (findMethod(cn, AM_CREATE_SCREEN, AM_CREATE_SCREEN_DESC) == null) {
            MethodNode m = new MethodNode(
                    Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                    AM_CREATE_SCREEN, AM_CREATE_SCREEN_DESC, null, null);
            InsnList il = m.instructions;
            il.add(new TypeInsnNode(Opcodes.NEW, ME_STORAGE_SCREEN));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ME_STORAGE_SCREEN, "<init>",
                    "(L" + ME_STORAGE_MENU + ";L" + INVENTORY + ";L" + COMPONENT + ";L" + SCREEN_STYLE + ";)V", false));
            il.add(new InsnNode(Opcodes.ARETURN));
            m.maxStack = 6;
            m.maxLocals = 4;
            cn.methods.add(m);
            changed = true;
            notes.add("+createPortableCellScreen");
        }

        if (findMethod(cn, AM_BIND_SCREEN, AM_BIND_SCREEN_DESC) == null) {
            MethodNode m = new MethodNode(
                    Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                    AM_BIND_SCREEN, AM_BIND_SCREEN_DESC, null, null);
            InsnList il = m.instructions;
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, BUILTIN_REGISTRIES, "MENU", "L" + REGISTRY + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, REGISTRY, "getKey",
                    "(Ljava/lang/Object;)L" + IDENTIFIER + ";", true));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, REGISTER_HELPER, "register",
                    "(L" + IDENTIFIER + ";Ljava/lang/Object;)V", true));
            il.add(new InsnNode(Opcodes.RETURN));
            m.maxStack = 3;
            m.maxLocals = 3;
            cn.methods.add(m);
            changed = true;
            notes.add("+bindScreen");
        }

        if (findMethod(cn, AM_REG_MENU_SCREENS, AM_REG_MENU_SCREENS_DESC) == null) {
            MethodNode m = new MethodNode(
                    Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                    AM_REG_MENU_SCREENS, AM_REG_MENU_SCREENS_DESC, null, null);
            InsnList il = m.instructions;
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InvokeDynamicInsnNode(
                    "register",
                    "(L" + REGISTER_HELPER + ";)L" + SCREEN_REGISTRAR + ";",
                    LMF_HANDLE,
                    Type.getMethodType("(L" + MENU_TYPE + ";L" + SCREEN_CTOR + ";)V"),
                    new Handle(Opcodes.H_INVOKESTATIC, AM_CLIENT, AM_BIND_SCREEN, AM_BIND_SCREEN_DESC, false),
                    Type.getMethodType("(L" + MENU_TYPE + ";L" + SCREEN_CTOR + ";)V")
            ));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, AM_MENUS, "PORTABLE_CHEMICAL_CELL_TYPE", "L" + MENU_TYPE + ";"));
            il.add(new InvokeDynamicInsnNode(
                    "create",
                    "()L" + STYLED_FACTORY + ";",
                    LMF_HANDLE,
                    Type.getMethodType("(L" + ABSTRACT_MENU + ";L" + INVENTORY + ";L" + COMPONENT
                            + ";L" + SCREEN_STYLE + ";)L" + SCREEN + ";"),
                    new Handle(Opcodes.H_INVOKESTATIC, AM_CLIENT, AM_CREATE_SCREEN, AM_CREATE_SCREEN_DESC, false),
                    Type.getMethodType(AM_CREATE_SCREEN_DESC)
            ));
            il.add(new LdcInsnNode(AM_STYLE_PATH));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, INIT_SCREENS, "register",
                    "(L" + SCREEN_REGISTRAR + ";L" + MENU_TYPE + ";L" + STYLED_FACTORY + ";Ljava/lang/String;)V", false));
            il.add(new InsnNode(Opcodes.RETURN));
            m.maxStack = 4;
            m.maxLocals = 1;
            cn.methods.add(m);
            changed = true;
            notes.add("+registerMenuScreens");
        }

        if (findMethod(cn, AM_REG_SCREENS, AM_REG_SCREENS_DESC) == null) {
            MethodNode m = new MethodNode(
                    Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                    AM_REG_SCREENS, AM_REG_SCREENS_DESC, null, null);
            InsnList il = m.instructions;
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, CLIENT_REGISTRIES, "MENU_SCREEN", "L" + RESOURCE_KEY + ";"));
            il.add(new InvokeDynamicInsnNode(
                    "accept",
                    "()Ljava/util/function/Consumer;",
                    LMF_HANDLE,
                    Type.getMethodType("(Ljava/lang/Object;)V"),
                    new Handle(Opcodes.H_INVOKESTATIC, AM_CLIENT, AM_REG_MENU_SCREENS, AM_REG_MENU_SCREENS_DESC, false),
                    Type.getMethodType(AM_REG_MENU_SCREENS_DESC)
            ));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, REGISTER_EVENT, "register",
                    "(L" + RESOURCE_KEY + ";Ljava/util/function/Consumer;)V", false));
            il.add(new InsnNode(Opcodes.RETURN));
            m.maxStack = 3;
            m.maxLocals = 1;
            cn.methods.add(m);
            changed = true;
            notes.add("+registerScreens");
        }

        MethodNode initMn = requireMethod(cn, "initialize", "(L" + EVENT_BUS + ";)V", AM_CLIENT);
        boolean alreadyWired = false;
        for (AbstractInsnNode insn : initMn.instructions.toArray()) {
            if (insn instanceof MethodInsnNode min && min.getOpcode() == Opcodes.INVOKEINTERFACE
                    && EVENT_BUS.equals(min.owner) && "addListener".equals(min.name)
                    && "(Ljava/lang/Class;Ljava/util/function/Consumer;)V".equals(min.desc)) {
                AbstractInsnNode prev = prevRealInsn(min);
                if (prev instanceof InvokeDynamicInsnNode indy
                        && indy.bsmArgs != null && indy.bsmArgs.length >= 2
                        && indy.bsmArgs[1] instanceof Handle h
                        && AM_CLIENT.equals(h.getOwner()) && AM_REG_SCREENS.equals(h.getName())) {
                    alreadyWired = true;
                }
            }
        }
        if (!alreadyWired) {
            AbstractInsnNode retInsn = null;
            for (AbstractInsnNode insn : initMn.instructions.toArray()) {
                if (insn.getOpcode() == Opcodes.RETURN) {
                    if (retInsn != null) {
                        throw new IllegalStateException("Multiple RETURN instructions in AppliedMekanisticsClient.initialize");
                    }
                    retInsn = insn;
                }
            }
            if (retInsn == null) {
                throw new IllegalStateException("Missing RETURN in AppliedMekanisticsClient.initialize");
            }
            InsnList inject = new InsnList();
            inject.add(new VarInsnNode(Opcodes.ALOAD, 0));
            inject.add(new LdcInsnNode(Type.getObjectType(REGISTER_EVENT)));
            inject.add(new InvokeDynamicInsnNode(
                    "accept",
                    "()Ljava/util/function/Consumer;",
                    LMF_HANDLE,
                    Type.getMethodType("(Ljava/lang/Object;)V"),
                    new Handle(Opcodes.H_INVOKESTATIC, AM_CLIENT, AM_REG_SCREENS, AM_REG_SCREENS_DESC, false),
                    Type.getMethodType(AM_REG_SCREENS_DESC)
            ));
            inject.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, EVENT_BUS, "addListener",
                    "(Ljava/lang/Class;Ljava/util/function/Consumer;)V", true));
            initMn.instructions.insertBefore(retInsn, inject);
            changed = true;
            notes.add("initialize:addListener(RegisterEvent)");
        }

        if (!changed) {
            System.out.println("OK " + APPMEK_JAR + " (AppliedMekanisticsClient already registers portable_chemical_cell screen)");
            return 0;
        }
        byte[] out = writeClass(cn);
        verifyClassBytes(out, AM_CLIENT);
        if (apply) {
            rewriteJar(jarPath, Map.of(AM_CLIENT_ENTRY, out));
            System.out.println("PATCHED " + APPMEK_JAR + " (1 class): " + String.join(", ", notes));
        } else {
            System.out.println("PENDING " + APPMEK_JAR + " (1 class): " + String.join(", ", notes));
        }
        return 1;
    }

    // -------------------------------------------------------------------------
    // Helpers
    // -------------------------------------------------------------------------
    private static boolean hasFieldNearby(AbstractInsnNode anchor, int maxBack, String owner, String name) {
        int seen = 0;
        for (AbstractInsnNode p = anchor.getPrevious(); p != null && seen < maxBack; p = p.getPrevious()) {
            if (p.getOpcode() < 0) continue;
            seen++;
            if (p instanceof FieldInsnNode fin && owner.equals(fin.owner) && name.equals(fin.name)) {
                return true;
            }
        }
        return false;
    }

    private static ClassNode readClass(byte[] bytes) {
        ClassReader cr = new ClassReader(bytes);
        ClassNode cn = new ClassNode(Opcodes.ASM9);
        cr.accept(cn, 0);
        return cn;
    }

    private static byte[] writeClass(ClassNode cn) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) {
                return mn;
            }
        }
        return null;
    }

    private static MethodNode requireMethod(ClassNode cn, String name, String desc, String ctx) {
        MethodNode mn = findMethod(cn, name, desc);
        if (mn == null) {
            throw new IllegalStateException("Missing method " + name + desc + " in " + ctx);
        }
        return mn;
    }

    private static AbstractInsnNode prevRealInsn(AbstractInsnNode n) {
        for (AbstractInsnNode p = n.getPrevious(); p != null; p = p.getPrevious()) {
            if (p.getOpcode() >= 0) return p;
        }
        return null;
    }

    private static AbstractInsnNode nextRealInsn(AbstractInsnNode n) {
        for (AbstractInsnNode p = n.getNext(); p != null; p = p.getNext()) {
            if (p.getOpcode() >= 0) return p;
        }
        return null;
    }

    private static void verifyClassBytes(byte[] bytes, String name) {
        StringWriter sw = new StringWriter();
        try {
            ClassReader cr = new ClassReader(bytes);
            CheckClassAdapter cca = new CheckClassAdapter(new ClassWriter(0), true);
            cr.accept(cca, 0);
        } catch (Throwable t) {
            t.printStackTrace(new PrintWriter(sw));
            throw new IllegalStateException("CheckClassAdapter failed for " + name + ":\n" + sw, t);
        }
    }

    private static byte[] readEntry(ZipFile zf, String name) throws IOException {
        ZipEntry ze = zf.getEntry(name);
        if (ze == null) {
            throw new FileNotFoundException("Missing entry: " + name + " in " + zf.getName());
        }
        try (InputStream is = zf.getInputStream(ze)) {
            return is.readAllBytes();
        }
    }

    private static void rewriteJar(Path jarPath, Map<String, byte[]> updates) throws IOException {
        Path tmpPath = jarPath.resolveSibling(jarPath.getFileName().toString() + ".swarmp1haz.tmp");
        try {
            try (ZipFile inZip = new ZipFile(jarPath.toFile());
                 ZipOutputStream outZip = new ZipOutputStream(new BufferedOutputStream(Files.newOutputStream(tmpPath)))) {
                Enumeration<? extends ZipEntry> entries = inZip.entries();
                while (entries.hasMoreElements()) {
                    ZipEntry ze = entries.nextElement();
                    String name = ze.getName();
                    byte[] replacement = updates.get(name);
                    byte[] raw;
                    ZipEntry outEntry = new ZipEntry(name);
                    if (replacement != null) {
                        raw = replacement;
                        outEntry.setTime(FIXED_ENTRY_TIME_MS);
                    } else {
                        try (InputStream is = inZip.getInputStream(ze)) {
                            raw = is.readAllBytes();
                        }
                        if (ze.getLastModifiedTime() != null) {
                            outEntry.setLastModifiedTime(ze.getLastModifiedTime());
                        }
                        if (ze.getExtra() != null) {
                            outEntry.setExtra(ze.getExtra());
                        }
                        if (ze.getComment() != null) {
                            outEntry.setComment(ze.getComment());
                        }
                    }
                    boolean keepStored = ze.isDirectory()
                            || ze.getMethod() == ZipEntry.STORED
                            || (replacement != null && name.toLowerCase(Locale.ROOT).endsWith(".jar"));
                    if (keepStored) {
                        CRC32 crc = new CRC32();
                        crc.update(raw);
                        outEntry.setMethod(ZipEntry.STORED);
                        outEntry.setSize(raw.length);
                        outEntry.setCompressedSize(raw.length);
                        outEntry.setCrc(crc.getValue());
                    } else {
                        outEntry.setMethod(ZipEntry.DEFLATED);
                    }
                    outZip.putNextEntry(outEntry);
                    if (raw.length > 0) {
                        outZip.write(raw);
                    }
                    outZip.closeEntry();
                }
            }
            IOException lastErr = null;
            for (int attempt = 0; attempt < 5; attempt++) {
                try {
                    Files.move(tmpPath, jarPath, StandardCopyOption.REPLACE_EXISTING);
                    lastErr = null;
                    break;
                } catch (IOException e) {
                    lastErr = e;
                    try {
                        Thread.sleep(500L);
                    } catch (InterruptedException ie) {
                        Thread.currentThread().interrupt();
                        throw e;
                    }
                }
            }
            if (lastErr != null) {
                throw lastErr;
            }
        } catch (Throwable t) {
            Files.deleteIfExists(tmpPath);
            throw t;
        }
    }
}
"""


def run_asm(mods_dir: Path, apply: bool, asm_dir: str | None) -> int:
    asm_jars = _find_asm_jars(asm_dir)
    cp = os.pathsep.join(str(p) for p in asm_jars)
    javac = _find_javac()
    java = _find_java()
    with tempfile.TemporaryDirectory(prefix="swarm_p1_haz_") as td:
        td_path = Path(td)
        src = td_path / "SwarmP1HazardsPatcher.java"
        src.write_text(JAVA_PATCHER_SOURCE, encoding="utf-8", newline="\n")
        c_res = subprocess.run(
            [javac, "--release", "21", "-cp", cp, "-d", str(td_path), str(src)],
            capture_output=True,
        )
        if c_res.returncode != 0:
            out = c_res.stdout.decode("utf-8", errors="replace")
            err = c_res.stderr.decode("utf-8", errors="replace")
            print(f"ERROR: javac failed:\n{out}{err}", file=sys.stderr)
            return 2
        mode = "apply" if apply else "check"
        r_res = subprocess.run(
            [java, "-cp", f"{td_path}{os.pathsep}{cp}", "SwarmP1HazardsPatcher", mode, str(mods_dir)],
            capture_output=True,
        )
        out = r_res.stdout.decode("utf-8", errors="replace").strip()
        err = r_res.stderr.decode("utf-8", errors="replace").strip()
        if out:
            print(out)
        if err:
            print(err, file=sys.stderr)
        return r_res.returncode


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Apply or check Swarm Phase 1 high-severity MC 26.4 hazard fixes."
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--apply", metavar="MODS_DIR", help="Apply fixes in MODS_DIR.")
    mode.add_argument("--check", metavar="MODS_DIR", help="Check fixes in MODS_DIR.")
    parser.add_argument("--asm-dir", default=None, help="Optional path to OW2 ASM jars directory.")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    apply = args.apply is not None
    mods_dir = Path(args.apply if apply else args.check)
    if not mods_dir.is_dir():
        print(f"ERROR: mods directory not found: {mods_dir}", file=sys.stderr)
        return 2
    return run_asm(mods_dir, apply=apply, asm_dir=args.asm_dir)


if __name__ == "__main__":
    raise SystemExit(main())
