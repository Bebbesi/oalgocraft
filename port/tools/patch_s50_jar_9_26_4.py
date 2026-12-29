#!/usr/bin/env python3
"""OalgoCraft S50 JAR-9 — Spellcasting & Curios Bytecode Bug-Fixer & Java 25 Optimizer.

Deterministic, idempotent OW2 ASM 9.11 bytecode bug-fixer & Java 25 optimizer
covering the exclusive JAR-9 slice (MC 26.4, NeoForge 26.4.0.32-beta, JDK 25):

  1. ArsNouveau-Suite-26.4.jar
     - Upgrade ars_additions.mixins.json (JAVA_17 -> JAVA_25), ars_nouveau.mixins.json (JAVA_21 -> JAVA_25),
       and nested nuggets-neoforge-26.4-1.1.1.jar mixin configs (JAVA_18/JAVA_21 -> JAVA_25, ZIP_STORED)
     - PacketConsumePotion.onServerReceived: guard inventorySlot < 0 (IndexOutOfBoundsException)
     - PacketSetLauncher.onServerReceived: guard player == null || inventorySlot < 0, and fix
       Flask Cannon vanilla PotionItem branch writing POTION_LAUNCHER onto launcherStack (local 4)
       instead of corrupting the potion bottle (local 3)
     - WarpScrollData.addToTooltip: guard ServerConfig.ENABLE_WARP_PORTALS.get() with isLoaded()
     - ScryEvents.playerTickEvent: null-guard getScryer(id) before fromTag(), add isLoaded(p),
       and eliminate duplicate getBlockState(p) in betweenClosed loop
     - RitualHarvest.tick: add isLoaded(pos) guard in betweenClosed loop & reuse cached BlockState
     - RitualOvergrowth.tick: add isLoaded(pos) guard in betweenClosed loop

  2. IronsSpellbooks-Suite-26.4.jar
     - ILecternPlaceable + LecternRendererMixin: erase handleCustomLecternPosing(PoseStack)V to
       (Ljava/lang/Object;)V so dedicated-server reflection (e.g. Rhino getDeclaredMethods) never
       throws NoClassDefFoundError on client-only PoseStack
     - MemoizedSupplier: add ACC_VOLATILE to value & proper volatile double-checked locking in get()
     - AbstractDomainEntity: track forced chunk ticket (TicketType.FORCED radius 20) in onActivation()
       and release via ServerChunkCache.removeTicketWithRadius in destroyDomain() & remove(RemovalReason)
     - SummonManager: move IronsDataStorage.INSTANCE.setDirty() inside savedSummons != null check
       in onSummonerLogin(), and replace Streams.of(getAllLevels()) pipeline in levelTick() with loop
     - CameraShakeManager: null-guard removeCameraShake & removeClientCameraShake, early-return on
       empty list in ClientTickEvent$Post handler, and replace per-frame Stream/sort/toList in
       ViewportEvent$ComputeCameraAngles handler with zero-alloc single-pass closest-shake loop
     - PortalFrameBlockEntity: null-guard portalData in teleport(), add isLoaded() guard before
       getBlockEntity() in ifOtherPortalFramePresent()
     - TooltipsUtils, AlchemistCauldronAdvancedHandler, AlchemistCauldronRecipeCategory,
       AlchemistCauldronRecipeMaker: guard ServerConfigs.*.get() with ServerConfigs.SPEC.isLoaded()
     - PlayerRecasts.tickRecasts: replace client per-tick stream().toList().forEach() with loop
     - SoulFireHooks.flush: early-return when ENTITIES_TO_SYNC is empty
     - AzAutoGlowingLayer.overridesDetermineRenderType: memoize reflection hierarchy walk in
       ConcurrentHashMap<Class<?>, Boolean>

  3. Curios-Suite-26.4.jar
     - CuriosCommonEvents:
       * tick(): check instanceof LivingEntity before ServerLifecycleHooks.getCurrentServer() and
         use CuriosApi.getCuriosInventoryOrNull() directly (zero Optional + lambda alloc)
       * lambda$tick$0(): defer SlotContext & Optional<ICurio> creation out of empty/unchanged slots,
         call CuriosApi.getCurioOrNull() + curioTick() directly, and fast-skip empty-to-empty matches
       * livingEquipmentChange(): use CuriosApi.getCuriosInventoryOrNull() directly & skip empty
         slot-modifier multimap handoffs
       * onBreakBlock(): guard droppedExperience <= 0 before allocating AtomicInteger
     - CuriosApi.isStackValid: eliminate TreeMap allocation & putAll() copy
     - SurfaceFlatnessFilter.shouldPlace: replace betweenClosedStream + 2 lambdas + 50x below()
       allocations with single-MutableBlockPos short-circuiting loop
     - ICurio.playBreakAnimation: replace in-loop Math.random() with ThreadLocalRandom.current().nextDouble()

  4. Puffish-Suite-26.4.jar
     - Upgrade puffish_attributes.mixins.json & puffish_skills.mixins.json (JAVA_17 -> JAVA_25)
     - VariablesImpl.evaluate & VariablesImpl$CombineVariables.evaluate: eliminate Stream/flatMap/
       Collectors.toMap allocations while preserving null-value NPE and duplicate-key ISE semantics
     - DamageTypeCondition.apply: replace HolderSet.stream().anyMatch() with indexed loop

  5. Placebo-Suite-26.4.jar
     - RecipeMapMixin: switch fastsuite$cache to ConcurrentHashMap and add lock-free get() fast-path
       before synchronized block in getCachedList()
     - CachedRecipeList: switch static class caches to ConcurrentHashMap, cache priority Comparator
       in <init>, fast-path empty candidates + empty alwaysCheck -> Stream.empty(), skip sort for <= 1

Safety invariants:
- Strictly uses ClassReader.accept(cn, 0) + ClassWriter(cr, ClassWriter.COMPUTE_MAXS) ONLY
  (never COMPUTE_FRAMES or EXPAND_FRAMES).
- Every added branch/helper carries explicit F_FULL FrameNodes matching exact local slots.
- Every modified class passes CheckClassAdapter + BasicVerifier before acceptance.
- Preserves ZIP_STORED for META-INF/jarjar/*.jar & directories; strips .SF/.RSA/.DSA/.EC signatures.
- Strictly idempotent: running --apply twice yields zero changes on the second run.

Usage:
  python port/tools/patch_s50_jar_9_26_4.py --check <mods_dir_or_jar>... [--asm-dir <dir>]
  python port/tools/patch_s50_jar_9_26_4.py --apply <mods_dir_or_jar>... [--asm-dir <dir>]
Exit codes: 0 ok/applied, 1 pending changes (--check), 2 error.
"""
from __future__ import annotations

import argparse
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from jar_tools import (
    find_asm_classpath,
    find_java_tools,
    verify_zip_integrity,
)

TARGET_JARS = (
    "ArsNouveau-Suite-26.4.jar",
    "Curios-Suite-26.4.jar",
    "IronsSpellbooks-Suite-26.4.jar",
    "Placebo-Suite-26.4.jar",
    "Puffish-Suite-26.4.jar",
)

JAVA_PATCHER = r"""
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

import java.io.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;

public final class S50Jar9Patcher {
    private static final String MARKER = "oalgo$s50Jar9Patched";
    private static final int MAX_MAJOR = 69;

    static final class Stats {
        int classesPatched;
        int resourcesPatched;
        int verifierRejected;
        List<String> notes = new ArrayList<>();
    }

    public static void main(String[] args) throws Exception {
        if (args.length < 2) {
            System.err.println("Usage: S50Jar9Patcher <check|apply> <jar1> [jar2 ...]");
            System.exit(2);
        }
        boolean apply = "apply".equals(args[0]);
        if (!apply && !"check".equals(args[0])) {
            System.err.println("Invalid mode: " + args[0]);
            System.exit(2);
        }
        boolean anyPending = false;
        boolean anyError = false;
        for (int i = 1; i < args.length; i++) {
            Path jar = Path.of(args[i]);
            if (!Files.isRegularFile(jar)) {
                System.err.println("MISSING_JAR: " + jar);
                System.exit(2);
            }
            Stats st = new Stats();
            boolean changed = processJar(jar, apply, st);
            if (changed) anyPending = true;
            if (st.verifierRejected > 0) anyError = true;
            System.out.printf("S50_JAR9 JAR=%s mode=%s changed=%s classes=%d resources=%d rejected=%d%n",
                jar.getFileName(), args[0], changed, st.classesPatched, st.resourcesPatched, st.verifierRejected);
            for (String note : st.notes) {
                System.out.println("  + " + note);
            }
        }
        if (anyError) {
            System.exit(2);
        }
        if (!apply && anyPending) {
            System.exit(1);
        }
    }

    private static boolean isSignatureEntry(String name) {
        String u = name.toUpperCase(Locale.ROOT);
        if (!u.startsWith("META-INF/")) return false;
        if (u.indexOf('/', 9) >= 0) return false;
        return u.endsWith(".SF") || u.endsWith(".RSA") || u.endsWith(".DSA") || u.endsWith(".EC");
    }

    private static boolean processJar(Path jarPath, boolean apply, Stats st) throws Exception {
        String jname = jarPath.getFileName().toString();
        byte[] orig = Files.readAllBytes(jarPath);
        List<ZipEntry> entries = new ArrayList<>();
        Map<String, byte[]> entryData = new LinkedHashMap<>();
        boolean hadSig = false;

        try (ZipInputStream zis = new ZipInputStream(new ByteArrayInputStream(orig))) {
            ZipEntry ze;
            while ((ze = zis.getNextEntry()) != null) {
                String name = ze.getName();
                if (isSignatureEntry(name)) {
                    hadSig = true;
                    continue;
                }
                if (entryData.containsKey(name)) continue;
                entries.add(ze);
                entryData.put(name, zis.readAllBytes());
            }
        }

        boolean anyChanged = false;
        Map<String, byte[]> replacements = new HashMap<>();

        for (ZipEntry ze : entries) {
            String name = ze.getName();
            byte[] data = entryData.get(name);
            if (name.equals("META-INF/jarjar/nuggets-neoforge-26.4-1.1.1.jar")
                && "ArsNouveau-Suite-26.4.jar".equals(jname)) {
                byte[] out = patchNuggetsNestedJar(data, st);
                if (out != null) {
                    anyChanged = true;
                    st.resourcesPatched++;
                    if (apply) replacements.put(name, out);
                }
                continue;
            }
            if (name.endsWith(".json") && shouldUpgradeMixinJson(jname, name)) {
                byte[] out = patchMixinJson(name, data, st);
                if (out != null) {
                    anyChanged = true;
                    st.resourcesPatched++;
                    if (apply) replacements.put(name, out);
                }
                continue;
            }
            if (!name.endsWith(".class") || name.equals("module-info.class") || name.startsWith("META-INF/versions/")) {
                continue;
            }
            String internal = name.substring(0, name.length() - 6);
            byte[] out = transformClass(jname, internal, data, st);
            if (out != null) {
                anyChanged = true;
                st.classesPatched++;
                if (apply) replacements.put(name, out);
            }
        }

        if (!anyChanged) return false;
        if (!apply) return true;

        Path tmp = jarPath.resolveSibling(jarPath.getFileName().toString() + ".s50tmp");
        try (ZipOutputStream zos = new ZipOutputStream(new BufferedOutputStream(Files.newOutputStream(tmp)))) {
            for (ZipEntry ze : entries) {
                String name = ze.getName();
                byte[] payload = replacements.getOrDefault(name, entryData.get(name));
                ZipEntry outZe = new ZipEntry(name);
                if (ze.getTime() > 0) outZe.setTime(ze.getTime());
                boolean mustStore = ze.isDirectory()
                    || (name.startsWith("META-INF/jarjar/") && name.endsWith(".jar"))
                    || ze.getMethod() == ZipEntry.STORED;
                if (mustStore) {
                    outZe.setMethod(ZipEntry.STORED);
                    outZe.setSize(payload.length);
                    outZe.setCompressedSize(payload.length);
                    CRC32 crc = new CRC32();
                    crc.update(payload);
                    outZe.setCrc(crc.getValue());
                } else {
                    outZe.setMethod(ZipEntry.DEFLATED);
                }
                zos.putNextEntry(outZe);
                if (!ze.isDirectory()) {
                    zos.write(payload);
                }
                zos.closeEntry();
            }
        }
        Files.move(tmp, jarPath, StandardCopyOption.REPLACE_EXISTING);
        return true;
    }

    private static boolean shouldUpgradeMixinJson(String jname, String entryName) {
        if ("ArsNouveau-Suite-26.4.jar".equals(jname)) {
            return "ars_additions.mixins.json".equals(entryName) || "ars_nouveau.mixins.json".equals(entryName);
        }
        if ("Puffish-Suite-26.4.jar".equals(jname)) {
            return "puffish_attributes.mixins.json".equals(entryName) || "puffish_skills.mixins.json".equals(entryName);
        }
        return false;
    }

    private static byte[] patchMixinJson(String name, byte[] data, Stats st) {
        String txt = new String(data, StandardCharsets.UTF_8);
        String updated = txt
            .replace("\"compatibilityLevel\": \"JAVA_17\"", "\"compatibilityLevel\": \"JAVA_25\"")
            .replace("\"compatibilityLevel\": \"JAVA_18\"", "\"compatibilityLevel\": \"JAVA_25\"")
            .replace("\"compatibilityLevel\": \"JAVA_21\"", "\"compatibilityLevel\": \"JAVA_25\"");
        if (updated.equals(txt)) return null;
        st.notes.add(name + ": compatibilityLevel -> JAVA_25");
        return updated.getBytes(StandardCharsets.UTF_8);
    }

    private static byte[] patchNuggetsNestedJar(byte[] jarBytes, Stats st) throws IOException {
        List<ZipEntry> innerEntries = new ArrayList<>();
        Map<String, byte[]> innerData = new LinkedHashMap<>();
        boolean changed = false;
        try (ZipInputStream zis = new ZipInputStream(new ByteArrayInputStream(jarBytes))) {
            ZipEntry ze;
            while ((ze = zis.getNextEntry()) != null) {
                String n = ze.getName();
                if (isSignatureEntry(n)) {
                    changed = true;
                    continue;
                }
                if (innerData.containsKey(n)) continue;
                byte[] payload = zis.readAllBytes();
                if ("nuggets.mixins.json".equals(n) || "nuggets.neoforge.mixins.json".equals(n)) {
                    byte[] updated = patchMixinJson("jarjar/nuggets::" + n, payload, st);
                    if (updated != null) {
                        payload = updated;
                        changed = true;
                    }
                }
                innerEntries.add(ze);
                innerData.put(n, payload);
            }
        }
        if (!changed) return null;
        ByteArrayOutputStream baos = new ByteArrayOutputStream(jarBytes.length);
        try (ZipOutputStream zos = new ZipOutputStream(baos)) {
            for (ZipEntry ze : innerEntries) {
                String n = ze.getName();
                byte[] payload = innerData.get(n);
                ZipEntry outZe = new ZipEntry(n);
                if (ze.getTime() > 0) outZe.setTime(ze.getTime());
                if (ze.isDirectory() || ze.getMethod() == ZipEntry.STORED) {
                    outZe.setMethod(ZipEntry.STORED);
                    outZe.setSize(payload.length);
                    outZe.setCompressedSize(payload.length);
                    CRC32 crc = new CRC32();
                    crc.update(payload);
                    outZe.setCrc(crc.getValue());
                } else {
                    outZe.setMethod(ZipEntry.DEFLATED);
                }
                zos.putNextEntry(outZe);
                if (!ze.isDirectory()) zos.write(payload);
                zos.closeEntry();
            }
        }
        return baos.toByteArray();
    }

    private static byte[] transformClass(String jname, String internal, byte[] orig, Stats st) {
        boolean match = isTargetClass(jname, internal);
        if (!match) return null;

        ClassReader cr = new ClassReader(orig);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);

        boolean isInterface = (cn.access & Opcodes.ACC_INTERFACE) != 0;
        if (!isInterface && hasField(cn, MARKER)) {
            return null;
        }

        boolean changed = false;
        switch (internal) {
            // 1. ArsNouveau-Suite-26.4.jar
            case "com/hollingsworth/arsnouveau/common/network/PacketConsumePotion":
                changed = patchPacketConsumePotion(cn, st);
                break;
            case "com/hollingsworth/arsnouveau/common/network/PacketSetLauncher":
                changed = patchPacketSetLauncher(cn, st);
                break;
            case "com/hollingsworth/arsnouveau/common/items/data/WarpScrollData":
                changed = patchWarpScrollData(cn, st);
                break;
            case "com/hollingsworth/arsnouveau/common/event/ScryEvents":
                changed = patchScryEvents(cn, st);
                break;
            case "com/hollingsworth/arsnouveau/common/ritual/RitualHarvest":
                changed = patchRitualHarvest(cn, st);
                break;
            case "com/hollingsworth/arsnouveau/common/ritual/RitualOvergrowth":
                changed = patchRitualOvergrowth(cn, st);
                break;

            // 2. IronsSpellbooks-Suite-26.4.jar
            case "io/redspace/ironsspellbooks/item/ILecternPlaceable":
                changed = patchILecternPlaceable(cn, st);
                break;
            case "io/redspace/ironsspellbooks/mixin/LecternRendererMixin":
                changed = patchLecternRendererMixin(cn, st);
                break;
            case "io/redspace/ironslib/util/MemoizedSupplier":
                changed = patchMemoizedSupplier(cn, st);
                break;
            case "net/acetheeldritchking/aces_spell_utils/entity/spells/AbstractDomainEntity":
                changed = patchAbstractDomainEntity(cn, st);
                break;
            case "io/redspace/ironsspellbooks/capabilities/magic/SummonManager":
                changed = patchSummonManager(cn, st);
                break;
            case "io/redspace/ironsspellbooks/api/util/CameraShakeManager":
                changed = patchCameraShakeManager(cn, st);
                break;
            case "io/redspace/ironsspellbooks/block/portal_frame/PortalFrameBlockEntity":
                changed = patchPortalFrameBlockEntity(cn, st);
                break;
            case "io/redspace/ironsspellbooks/util/TooltipsUtils":
                changed = patchIronsServerConfigCalls(cn, "formatActiveSpellTooltip", st);
                break;
            case "io/redspace/ironsspellbooks/jei/AlchemistCauldronAdvancedHandler":
                changed = patchIronsServerConfigCalls(cn, null, st);
                break;
            case "io/redspace/ironsspellbooks/jei/AlchemistCauldronRecipeCategory":
                changed = patchIronsServerConfigCalls(cn, "draw", st);
                break;
            case "io/redspace/ironsspellbooks/jei/AlchemistCauldronRecipeMaker":
                changed = patchIronsServerConfigCalls(cn, "getPotionRecipes", st);
                break;
            case "io/redspace/ironsspellbooks/capabilities/magic/PlayerRecasts":
                changed = patchPlayerRecasts(cn, st);
                break;
            case "io/redspace/ironslib/soulfire/SoulFireHooks":
                changed = patchSoulFireHooks(cn, st);
                break;
            case "mod/azure/azurelib/render/layer/AzAutoGlowingLayer":
                changed = patchAzAutoGlowingLayer(cn, st);
                break;

            // 3. Curios-Suite-26.4.jar
            case "top/theillusivec4/curios/common/CuriosCommonEvents":
                changed = patchCuriosCommonEvents(cn, st);
                break;
            case "top/theillusivec4/curios/api/CuriosApi":
                changed = patchCuriosApi(cn, st);
                break;
            case "artifacts/world/placement/SurfaceFlatnessFilter":
                changed = patchSurfaceFlatnessFilter(cn, st);
                break;
            case "top/theillusivec4/curios/api/type/capability/ICurio":
                changed = patchICurioBreakAnim(cn, st);
                break;

            // 4. Puffish-Suite-26.4.jar
            case "net/puffish/skillsmod/impl/calculation/VariablesImpl":
                changed = patchVariablesImpl(cn, st);
                break;
            case "net/puffish/skillsmod/impl/calculation/VariablesImpl$CombineVariables":
                changed = patchCombineVariables(cn, st);
                break;
            case "net/puffish/skillsmod/calculation/operation/builtin/DamageTypeCondition":
                changed = patchDamageTypeCondition(cn, st);
                break;

            // 5. Placebo-Suite-26.4.jar
            case "dev/shadowsoffire/fastsuite/mixin/RecipeMapMixin":
                changed = patchRecipeMapMixin(cn, st);
                break;
            case "dev/shadowsoffire/fastsuite/CachedRecipeList":
                changed = patchCachedRecipeList(cn, st);
                break;

            default:
                return null;
        }

        if (!changed) return null;

        if (!isInterface) {
            addMarker(cn);
        }

        if ((cn.version & 0xFFFF) > MAX_MAJOR) {
            cn.version = MAX_MAJOR;
        }

        // Strict COMPUTE_MAXS ONLY (never COMPUTE_FRAMES)
        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] bytes = cw.toByteArray();

        if (!verifyClass(internal, bytes, st)) {
            st.verifierRejected++;
            return null;
        }
        return bytes;
    }

    private static boolean isTargetClass(String jname, String internal) {
        if ("ArsNouveau-Suite-26.4.jar".equals(jname)) {
            return internal.equals("com/hollingsworth/arsnouveau/common/network/PacketConsumePotion")
                || internal.equals("com/hollingsworth/arsnouveau/common/network/PacketSetLauncher")
                || internal.equals("com/hollingsworth/arsnouveau/common/items/data/WarpScrollData")
                || internal.equals("com/hollingsworth/arsnouveau/common/event/ScryEvents")
                || internal.equals("com/hollingsworth/arsnouveau/common/ritual/RitualHarvest")
                || internal.equals("com/hollingsworth/arsnouveau/common/ritual/RitualOvergrowth");
        }
        if ("IronsSpellbooks-Suite-26.4.jar".equals(jname)) {
            return internal.equals("io/redspace/ironsspellbooks/item/ILecternPlaceable")
                || internal.equals("io/redspace/ironsspellbooks/mixin/LecternRendererMixin")
                || internal.equals("io/redspace/ironslib/util/MemoizedSupplier")
                || internal.equals("net/acetheeldritchking/aces_spell_utils/entity/spells/AbstractDomainEntity")
                || internal.equals("io/redspace/ironsspellbooks/capabilities/magic/SummonManager")
                || internal.equals("io/redspace/ironsspellbooks/api/util/CameraShakeManager")
                || internal.equals("io/redspace/ironsspellbooks/block/portal_frame/PortalFrameBlockEntity")
                || internal.equals("io/redspace/ironsspellbooks/util/TooltipsUtils")
                || internal.equals("io/redspace/ironsspellbooks/jei/AlchemistCauldronAdvancedHandler")
                || internal.equals("io/redspace/ironsspellbooks/jei/AlchemistCauldronRecipeCategory")
                || internal.equals("io/redspace/ironsspellbooks/jei/AlchemistCauldronRecipeMaker")
                || internal.equals("io/redspace/ironsspellbooks/capabilities/magic/PlayerRecasts")
                || internal.equals("io/redspace/ironslib/soulfire/SoulFireHooks")
                || internal.equals("mod/azure/azurelib/render/layer/AzAutoGlowingLayer");
        }
        if ("Curios-Suite-26.4.jar".equals(jname)) {
            return internal.equals("top/theillusivec4/curios/common/CuriosCommonEvents")
                || internal.equals("top/theillusivec4/curios/api/CuriosApi")
                || internal.equals("artifacts/world/placement/SurfaceFlatnessFilter")
                || internal.equals("top/theillusivec4/curios/api/type/capability/ICurio");
        }
        if ("Puffish-Suite-26.4.jar".equals(jname)) {
            return internal.equals("net/puffish/skillsmod/impl/calculation/VariablesImpl")
                || internal.equals("net/puffish/skillsmod/impl/calculation/VariablesImpl$CombineVariables")
                || internal.equals("net/puffish/skillsmod/calculation/operation/builtin/DamageTypeCondition");
        }
        if ("Placebo-Suite-26.4.jar".equals(jname)) {
            return internal.equals("dev/shadowsoffire/fastsuite/mixin/RecipeMapMixin")
                || internal.equals("dev/shadowsoffire/fastsuite/CachedRecipeList");
        }
        return false;
    }

    private static boolean verifyClass(String internal, byte[] bytes, Stats st) {
        try {
            ClassReader cr = new ClassReader(bytes);
            ClassNode cn = new ClassNode();
            cr.accept(new CheckClassAdapter(cn, true), 0);

            // Duplicate (name, desc) member check
            Set<String> fields = new HashSet<>();
            for (FieldNode fn : cn.fields) {
                if (!fields.add(fn.name + ":" + fn.desc)) {
                    System.err.println("VERIFY_FAIL dup field in " + internal + ": " + fn.name + " " + fn.desc);
                    return false;
                }
            }
            Set<String> methods = new HashSet<>();
            for (MethodNode mn : cn.methods) {
                if (!methods.add(mn.name + mn.desc)) {
                    System.err.println("VERIFY_FAIL dup method in " + internal + ": " + mn.name + mn.desc);
                    return false;
                }
                if (mn.instructions.size() > 0) {
                    Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
                    analyzer.analyze(cn.name, mn);
                }
            }
            return true;
        } catch (Throwable t) {
            System.err.println("VERIFY_FAIL " + internal + ": " + t);
            t.printStackTrace(System.err);
            return false;
        }
    }

    private static boolean hasField(ClassNode cn, String name) {
        for (FieldNode fn : cn.fields) {
            if (name.equals(fn.name)) return true;
        }
        return false;
    }

    private static boolean hasMethod(ClassNode cn, String name, String desc) {
        return findMethod(cn, name, desc) != null;
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && (desc == null || desc.equals(mn.desc))) return mn;
        }
        return null;
    }

    private static void addMarker(ClassNode cn) {
        if (!hasField(cn, MARKER)) {
            cn.fields.add(new FieldNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
                MARKER, "Z", null, Integer.valueOf(1)));
        }
    }

    private static AbstractInsnNode prevReal(AbstractInsnNode n) {
        AbstractInsnNode p = n.getPrevious();
        while (p != null && (p.getOpcode() == -1)) {
            p = p.getPrevious();
        }
        return p;
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        AbstractInsnNode p = n.getNext();
        while (p != null && (p.getOpcode() == -1)) {
            p = p.getNext();
        }
        return p;
    }

    // =========================================================================
    // 1. ArsNouveau-Suite-26.4.jar
    // =========================================================================

    private static boolean patchPacketConsumePotion(ClassNode cn, Stats st) {
        MethodNode mn = findMethod(cn, "onServerReceived",
            "(Lnet/minecraft/server/MinecraftServer;Lnet/minecraft/server/level/ServerPlayer;)V");
        if (mn == null) return false;

        LabelNode lOk = new LabelNode();
        InsnList pre = new InsnList();
        pre.add(new VarInsnNode(Opcodes.ALOAD, 0));
        pre.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "inventorySlot", "I"));
        pre.add(new JumpInsnNode(Opcodes.IFGE, lOk));
        pre.add(new InsnNode(Opcodes.RETURN));
        pre.add(lOk);
        pre.add(new FrameNode(Opcodes.F_FULL, 3,
            new Object[]{cn.name, "net/minecraft/server/MinecraftServer", "net/minecraft/server/level/ServerPlayer"},
            0, new Object[]{}));
        mn.instructions.insert(pre);
        st.notes.add("PacketConsumePotion.onServerReceived: guard inventorySlot < 0");
        return true;
    }

    private static boolean patchPacketSetLauncher(ClassNode cn, Stats st) {
        MethodNode mn = findMethod(cn, "onServerReceived",
            "(Lnet/minecraft/server/MinecraftServer;Lnet/minecraft/server/level/ServerPlayer;)V");
        if (mn == null) return false;

        // 1. Fix upstream bug: in the vanilla PotionItem else-branch, replace `aload_3` (potion stack)
        //    right before GETSTATIC DataComponentRegistry.POTION_LAUNCHER with `aload 4` (launcherStack).
        boolean fixedSlot = false;
        int seenPotionLauncher = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi
                && fi.getOpcode() == Opcodes.GETSTATIC
                && "com/hollingsworth/arsnouveau/setup/registry/DataComponentRegistry".equals(fi.owner)
                && "POTION_LAUNCHER".equals(fi.name)) {
                seenPotionLauncher++;
                if (seenPotionLauncher == 2) {
                    AbstractInsnNode prev = prevReal(fi);
                    if (prev instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 3) {
                        vi.var = 4;
                        fixedSlot = true;
                        break;
                    }
                }
            }
        }
        if (!fixedSlot) return false;

        // 2. Guard player == null || this.inventorySlot < 0 at entry
        LabelNode lRet = new LabelNode();
        LabelNode lOk = new LabelNode();
        InsnList pre = new InsnList();
        pre.add(new VarInsnNode(Opcodes.ALOAD, 2));
        pre.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        pre.add(new VarInsnNode(Opcodes.ALOAD, 0));
        pre.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "inventorySlot", "I"));
        pre.add(new JumpInsnNode(Opcodes.IFGE, lOk));
        pre.add(lRet);
        pre.add(new FrameNode(Opcodes.F_FULL, 3,
            new Object[]{cn.name, "net/minecraft/server/MinecraftServer", "net/minecraft/server/level/ServerPlayer"},
            0, new Object[]{}));
        pre.add(new InsnNode(Opcodes.RETURN));
        pre.add(lOk);
        pre.add(new FrameNode(Opcodes.F_FULL, 3,
            new Object[]{cn.name, "net/minecraft/server/MinecraftServer", "net/minecraft/server/level/ServerPlayer"},
            0, new Object[]{}));
        mn.instructions.insert(pre);

        st.notes.add("PacketSetLauncher.onServerReceived: guard player==null||slot<0 + fix vanilla potion aload_3->aload_4");
        return true;
    }

    private static boolean patchWarpScrollData(ClassNode cn, Stats st) {
        MethodNode mn = findMethod(cn, "addToTooltip",
            "(Lnet/minecraft/world/item/Item$TooltipContext;Ljava/util/function/Consumer;Lnet/minecraft/world/item/TooltipFlag;Lnet/minecraft/core/component/DataComponentGetter;)V");
        if (mn == null) return false;

        boolean replaced = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                && "net/neoforged/neoforge/common/ModConfigSpec$BooleanValue".equals(mi.owner)
                && "get".equals(mi.name)
                && "()Ljava/lang/Object;".equals(mi.desc)) {
                AbstractInsnNode prev = prevReal(mi);
                if (prev instanceof FieldInsnNode fi
                    && fi.getOpcode() == Opcodes.GETSTATIC
                    && "com/hollingsworth/arsnouveau/setup/config/ServerConfig".equals(fi.owner)
                    && "ENABLE_WARP_PORTALS".equals(fi.name)) {
                    mn.instructions.set(mi, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name,
                        "oalgo$safeArsServerConfigGet",
                        "(Lnet/neoforged/neoforge/common/ModConfigSpec$ConfigValue;)Ljava/lang/Object;", false));
                    replaced = true;
                    break;
                }
            }
        }
        if (!replaced) return false;

        if (!hasMethod(cn, "oalgo$safeArsServerConfigGet",
            "(Lnet/neoforged/neoforge/common/ModConfigSpec$ConfigValue;)Ljava/lang/Object;")) {
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                "oalgo$safeArsServerConfigGet",
                "(Lnet/neoforged/neoforge/common/ModConfigSpec$ConfigValue;)Ljava/lang/Object;", null, null);
            LabelNode lDefault = new LabelNode();
            h.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC,
                "com/hollingsworth/arsnouveau/setup/config/ServerConfig", "SERVER_CONFIG",
                "Lnet/neoforged/neoforge/common/ModConfigSpec;"));
            h.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lDefault));
            h.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC,
                "com/hollingsworth/arsnouveau/setup/config/ServerConfig", "SERVER_CONFIG",
                "Lnet/neoforged/neoforge/common/ModConfigSpec;"));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                "net/neoforged/neoforge/common/ModConfigSpec", "isLoaded", "()Z", false));
            h.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lDefault));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                "net/neoforged/neoforge/common/ModConfigSpec$ConfigValue", "get", "()Ljava/lang/Object;", false));
            h.instructions.add(new InsnNode(Opcodes.ARETURN));
            h.instructions.add(lDefault);
            h.instructions.add(new FrameNode(Opcodes.F_FULL, 1,
                new Object[]{"net/neoforged/neoforge/common/ModConfigSpec$ConfigValue"}, 0, new Object[]{}));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                "net/neoforged/neoforge/common/ModConfigSpec$ConfigValue", "getDefault", "()Ljava/lang/Object;", false));
            h.instructions.add(new InsnNode(Opcodes.ARETURN));
            h.maxStack = 2;
            h.maxLocals = 1;
            cn.methods.add(h);
        }
        st.notes.add("WarpScrollData.addToTooltip: guard ServerConfig.ENABLE_WARP_PORTALS.get() with isLoaded()");
        return true;
    }

    private static boolean patchScryEvents(ClassNode cn, Stats st) {
        MethodNode mn = findMethod(cn, "playerTickEvent",
            "(Lnet/neoforged/neoforge/event/tick/PlayerTickEvent$Post;)V");
        if (mn == null) return false;

        // 1. Replace IScryer.fromTag(CompoundTag) with null-safe helper oalgo$safeFromTag(IScryer, CompoundTag)
        boolean fixedFromTag = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                && mi.getOpcode() == Opcodes.INVOKEINTERFACE
                && "com/hollingsworth/arsnouveau/api/scrying/IScryer".equals(mi.owner)
                && "fromTag".equals(mi.name)
                && "(Lnet/minecraft/nbt/CompoundTag;)Lcom/hollingsworth/arsnouveau/api/scrying/IScryer;".equals(mi.desc)) {
                mn.instructions.set(mi, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name,
                    "oalgo$safeFromTag",
                    "(Lcom/hollingsworth/arsnouveau/api/scrying/IScryer;Lnet/minecraft/nbt/CompoundTag;)Lcom/hollingsworth/arsnouveau/api/scrying/IScryer;",
                    false));
                fixedFromTag = true;
                break;
            }
        }
        if (!fixedFromTag) return false;

        // 2. Replace betweenClosed loop body (after `astore 10` until `putstatic ClientInfo.scryingPositions`)
        //    with call to oalgo$processScryPos(Level, BlockPos, IScryer, Player, List)Z.
        AbstractInsnNode astore10 = null;
        AbstractInsnNode putStaticPos = null;
        LabelNode loopHead = null;
        LabelNode loopExit = null;

        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                && "java/util/Iterator".equals(mi.owner)
                && "hasNext".equals(mi.name)) {
                // Find loopHead label just before `aload 9` preceding hasNext
                AbstractInsnNode p = mi.getPrevious();
                while (p != null && !(p instanceof LabelNode)) p = p.getPrevious();
                if (p instanceof LabelNode ln) loopHead = ln;
                AbstractInsnNode nx = nextReal(mi);
                if (nx instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFEQ) {
                    loopExit = ji.label;
                }
            }
            if (n instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ASTORE && vi.var == 10) {
                astore10 = vi;
            }
            if (n instanceof FieldInsnNode fi
                && fi.getOpcode() == Opcodes.PUTSTATIC
                && "com/hollingsworth/arsnouveau/client/ClientInfo".equals(fi.owner)
                && "scryingPositions".equals(fi.name)) {
                putStaticPos = fi;
            }
        }

        boolean optLoop = false;
        if (astore10 != null && loopHead != null && loopExit != null && putStaticPos != null) {
            // Delete instructions strictly between astore10 and loopExit (exclusive)
            AbstractInsnNode cur = astore10.getNext();
            while (cur != null && cur != loopExit) {
                AbstractInsnNode next = cur.getNext();
                mn.instructions.remove(cur);
                cur = next;
            }
            // Also make sure the FrameNode right after loopExit is explicit F_FULL (9 locals 0..8)
            AbstractInsnNode afterExit = loopExit.getNext();
            while (afterExit != null && (afterExit instanceof LineNumberNode)) {
                afterExit = afterExit.getNext();
            }
            if (afterExit instanceof FrameNode fn) {
                mn.instructions.set(fn, new FrameNode(Opcodes.F_FULL, 9,
                    new Object[]{
                        "net/neoforged/neoforge/event/tick/PlayerTickEvent$Post",
                        "java/util/List",
                        "net/minecraft/nbt/CompoundTag",
                        "net/minecraft/nbt/CompoundTag",
                        "com/hollingsworth/arsnouveau/api/scrying/IScryer",
                        "net/minecraft/world/entity/player/Player",
                        "net/minecraft/world/level/Level",
                        "net/minecraft/core/Vec3i",
                        "net/minecraft/core/BlockPos"
                    }, 0, new Object[]{}));
            }
            // Strip stale LocalVariableNode for slot 10 spanning deleted labels if any
            if (mn.localVariables != null) {
                mn.localVariables.removeIf(lv -> lv.index == 10);
            }

            InsnList body = new InsnList();
            body.add(new VarInsnNode(Opcodes.ALOAD, 6));
            body.add(new VarInsnNode(Opcodes.ALOAD, 10));
            body.add(new VarInsnNode(Opcodes.ALOAD, 4));
            body.add(new VarInsnNode(Opcodes.ALOAD, 5));
            body.add(new VarInsnNode(Opcodes.ALOAD, 1));
            body.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$processScryPos",
                "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;Lcom/hollingsworth/arsnouveau/api/scrying/IScryer;Lnet/minecraft/world/entity/player/Player;Ljava/util/List;)Z",
                false));
            body.add(new JumpInsnNode(Opcodes.IFEQ, loopExit));
            body.add(new JumpInsnNode(Opcodes.GOTO, loopHead));
            mn.instructions.insert(astore10, body);
            optLoop = true;
        }

        // Helper 1: oalgo$safeFromTag
        if (!hasMethod(cn, "oalgo$safeFromTag",
            "(Lcom/hollingsworth/arsnouveau/api/scrying/IScryer;Lnet/minecraft/nbt/CompoundTag;)Lcom/hollingsworth/arsnouveau/api/scrying/IScryer;")) {
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                "oalgo$safeFromTag",
                "(Lcom/hollingsworth/arsnouveau/api/scrying/IScryer;Lnet/minecraft/nbt/CompoundTag;)Lcom/hollingsworth/arsnouveau/api/scrying/IScryer;",
                null, null);
            LabelNode lNonNull = new LabelNode();
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, lNonNull));
            h.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
            h.instructions.add(new InsnNode(Opcodes.ARETURN));
            h.instructions.add(lNonNull);
            h.instructions.add(new FrameNode(Opcodes.F_FULL, 2,
                new Object[]{"com/hollingsworth/arsnouveau/api/scrying/IScryer", "net/minecraft/nbt/CompoundTag"},
                0, new Object[]{}));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE,
                "com/hollingsworth/arsnouveau/api/scrying/IScryer", "fromTag",
                "(Lnet/minecraft/nbt/CompoundTag;)Lcom/hollingsworth/arsnouveau/api/scrying/IScryer;", true));
            h.instructions.add(new InsnNode(Opcodes.ARETURN));
            h.maxStack = 2;
            h.maxLocals = 2;
            cn.methods.add(h);
        }

        // Helper 2: oalgo$processScryPos(Level world, BlockPos p, IScryer scryer, Player player, List out)Z
        if (optLoop && !hasMethod(cn, "oalgo$processScryPos",
            "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;Lcom/hollingsworth/arsnouveau/api/scrying/IScryer;Lnet/minecraft/world/entity/player/Player;Ljava/util/List;)Z")) {
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                "oalgo$processScryPos",
                "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;Lcom/hollingsworth/arsnouveau/api/scrying/IScryer;Lnet/minecraft/world/entity/player/Player;Ljava/util/List;)Z",
                null, null);
            Object[] baseLocals = new Object[]{
                "net/minecraft/world/level/Level",
                "net/minecraft/core/BlockPos",
                "com/hollingsworth/arsnouveau/api/scrying/IScryer",
                "net/minecraft/world/entity/player/Player",
                "java/util/List"
            };
            Object[] stateLocals = new Object[]{
                "net/minecraft/world/level/Level",
                "net/minecraft/core/BlockPos",
                "com/hollingsworth/arsnouveau/api/scrying/IScryer",
                "net/minecraft/world/entity/player/Player",
                "java/util/List",
                "net/minecraft/world/level/block/state/BlockState"
            };
            LabelNode lCont = new LabelNode();
            LabelNode lCheckState = new LabelNode();
            LabelNode lCheckMax = new LabelNode();
            LabelNode lCheckReveal = new LabelNode();

            // if (world.isOutsideBuildHeight(p) || !world.isLoaded(p)) return true;
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                "net/minecraft/world/level/Level", "isOutsideBuildHeight", "(Lnet/minecraft/core/BlockPos;)Z", false));
            h.instructions.add(new JumpInsnNode(Opcodes.IFNE, lCont));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                "net/minecraft/world/level/Level", "isLoaded", "(Lnet/minecraft/core/BlockPos;)Z", false));
            h.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lCont));

            // BlockState bs = world.getBlockState(p);
            h.instructions.add(lCheckState);
            h.instructions.add(new FrameNode(Opcodes.F_FULL, 5, baseLocals, 0, new Object[]{}));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                "net/minecraft/world/level/Level", "getBlockState",
                "(Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/state/BlockState;", false));
            h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 5));

            // if (bs.isAir()) return true;
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                "net/minecraft/world/level/block/state/BlockState", "isAir", "()Z", false));
            h.instructions.add(new JumpInsnNode(Opcodes.IFNE, lCont));

            // if (out.size() >= scryer.getScryMax()) return false;
            h.instructions.add(lCheckMax);
            h.instructions.add(new FrameNode(Opcodes.F_FULL, 6, stateLocals, 0, new Object[]{}));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE,
                "com/hollingsworth/arsnouveau/api/scrying/IScryer", "getScryMax", "()I", true));
            h.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPLT, lCheckReveal));
            h.instructions.add(new InsnNode(Opcodes.ICONST_0));
            h.instructions.add(new InsnNode(Opcodes.IRETURN));

            // if (scryer.shouldRevealBlock(bs, p, player)) out.add(p.immutable());
            h.instructions.add(lCheckReveal);
            h.instructions.add(new FrameNode(Opcodes.F_FULL, 6, stateLocals, 0, new Object[]{}));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE,
                "com/hollingsworth/arsnouveau/api/scrying/IScryer", "shouldRevealBlock",
                "(Lnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/entity/player/Player;)Z",
                true));
            h.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lCont));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                "net/minecraft/core/BlockPos", "immutable", "()Lnet/minecraft/core/BlockPos;", false));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE,
                "java/util/List", "add", "(Ljava/lang/Object;)Z", true));
            h.instructions.add(new InsnNode(Opcodes.POP));

            h.instructions.add(lCont);
            h.instructions.add(new FrameNode(Opcodes.F_FULL, 5, baseLocals, 0, new Object[]{}));
            h.instructions.add(new InsnNode(Opcodes.ICONST_1));
            h.instructions.add(new InsnNode(Opcodes.IRETURN));
            h.maxStack = 4;
            h.maxLocals = 6;
            cn.methods.add(h);
        }

        st.notes.add("ScryEvents.playerTickEvent: null-guard getScryer + isLoaded + single getBlockState");
        return true;
    }

    private static boolean patchRitualHarvest(ClassNode cn, Stats st) {
        MethodNode mn = findMethod(cn, "tick", "()V");
        if (mn == null) return false;

        // Find the betweenClosed Iterator loopHead label & `astore 6` (blockpos)
        LabelNode loopHead = null;
        AbstractInsnNode astore6 = null;
        boolean reusedState = false;

        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                && "java/util/Iterator".equals(mi.owner)
                && "hasNext".equals(mi.name)) {
                AbstractInsnNode p = mi.getPrevious();
                while (p != null && !(p instanceof LabelNode)) p = p.getPrevious();
                if (p instanceof LabelNode ln) loopHead = ln;
            }
            if (astore6 == null && n instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ASTORE && vi.var == 6) {
                astore6 = vi;
            }
            // Also eliminate redundant world.getBlockState(blockpos) before checkcast CropBlock (reuse local 7)
            if (!reusedState
                && n instanceof TypeInsnNode ti
                && ti.getOpcode() == Opcodes.CHECKCAST
                && "net/minecraft/world/level/block/CropBlock".equals(ti.desc)) {
                AbstractInsnNode mGetBlock = prevReal(ti);
                AbstractInsnNode mGetState = mGetBlock != null ? prevReal(mGetBlock) : null;
                AbstractInsnNode vPos = mGetState != null ? prevReal(mGetState) : null;
                AbstractInsnNode vWorld = vPos != null ? prevReal(vPos) : null;
                if (mGetBlock instanceof MethodInsnNode mgb && "getBlock".equals(mgb.name)
                    && mGetState instanceof MethodInsnNode mgs && "getBlockState".equals(mgs.name)
                    && vPos instanceof VarInsnNode vp && vp.getOpcode() == Opcodes.ALOAD && vp.var == 6
                    && vWorld instanceof VarInsnNode vw && vw.getOpcode() == Opcodes.ALOAD && vw.var == 1) {
                    mn.instructions.remove(vw);
                    mn.instructions.remove(vp);
                    mn.instructions.set(mgs, new VarInsnNode(Opcodes.ALOAD, 7));
                    reusedState = true;
                }
            }
        }

        if (loopHead == null || astore6 == null) return false;
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 1));
        guard.add(new VarInsnNode(Opcodes.ALOAD, 6));
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
            "net/minecraft/world/level/Level", "isLoaded", "(Lnet/minecraft/core/BlockPos;)Z", false));
        guard.add(new JumpInsnNode(Opcodes.IFEQ, loopHead));
        mn.instructions.insert(astore6, guard);

        st.notes.add("RitualHarvest.tick: guard world.isLoaded(pos) in betweenClosed loop" + (reusedState ? " + reuse cached BlockState" : ""));
        return true;
    }

    private static boolean patchRitualOvergrowth(ClassNode cn, Stats st) {
        MethodNode mn = findMethod(cn, "tick", "()V");
        if (mn == null) return false;

        // Second Iterator loop is the BlockPos.betweenClosed loop (first is animals AgeableMob loop)
        boolean seenBetweenClosed = false;
        LabelNode loopHead = null;
        AbstractInsnNode astore6 = null;

        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                && "net/minecraft/core/BlockPos".equals(mi.owner)
                && "betweenClosed".equals(mi.name)) {
                seenBetweenClosed = true;
            }
            if (seenBetweenClosed && loopHead == null
                && n instanceof MethodInsnNode mi
                && "java/util/Iterator".equals(mi.owner)
                && "hasNext".equals(mi.name)) {
                AbstractInsnNode p = mi.getPrevious();
                while (p != null && !(p instanceof LabelNode)) p = p.getPrevious();
                if (p instanceof LabelNode ln) loopHead = ln;
            }
            if (seenBetweenClosed && loopHead != null && astore6 == null
                && n instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ASTORE && vi.var == 6) {
                astore6 = vi;
                break;
            }
        }
        if (loopHead == null || astore6 == null) return false;

        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 1));
        guard.add(new VarInsnNode(Opcodes.ALOAD, 6));
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
            "net/minecraft/world/level/Level", "isLoaded", "(Lnet/minecraft/core/BlockPos;)Z", false));
        guard.add(new JumpInsnNode(Opcodes.IFEQ, loopHead));
        mn.instructions.insert(astore6, guard);

        st.notes.add("RitualOvergrowth.tick: guard world.isLoaded(pos) in betweenClosed loop");
        return true;
    }

    // =========================================================================
    // 2. IronsSpellbooks-Suite-26.4.jar
    // =========================================================================

    private static boolean patchILecternPlaceable(ClassNode cn, Stats st) {
        MethodNode mn = findMethod(cn, "handleCustomLecternPosing", "(Lcom/mojang/blaze3d/vertex/PoseStack;)V");
        if (mn == null) return false;
        mn.desc = "(Ljava/lang/Object;)V";
        if (mn.localVariables != null) {
            for (LocalVariableNode lv : mn.localVariables) {
                if ("Lcom/mojang/blaze3d/vertex/PoseStack;".equals(lv.desc)) {
                    lv.desc = "Ljava/lang/Object;";
                }
            }
        }
        st.notes.add("ILecternPlaceable.handleCustomLecternPosing: erase PoseStack -> Object (fixes server Rhino NCDFE)");
        return true;
    }

    private static boolean patchLecternRendererMixin(ClassNode cn, Stats st) {
        boolean changed = false;
        for (MethodNode mn : cn.methods) {
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKEINTERFACE
                    && "io/redspace/ironsspellbooks/item/ILecternPlaceable".equals(mi.owner)
                    && "handleCustomLecternPosing".equals(mi.name)
                    && "(Lcom/mojang/blaze3d/vertex/PoseStack;)V".equals(mi.desc)) {
                    mi.desc = "(Ljava/lang/Object;)V";
                    changed = true;
                }
            }
        }
        if (changed) {
            st.notes.add("LecternRendererMixin: update ILecternPlaceable.handleCustomLecternPosing callsite -> (Object)V");
        }
        return changed;
    }

    private static boolean patchMemoizedSupplier(ClassNode cn, Stats st) {
        FieldNode valField = null;
        for (FieldNode fn : cn.fields) {
            if ("value".equals(fn.name) && "Ljava/lang/Object;".equals(fn.desc)) {
                valField = fn;
                break;
            }
        }
        MethodNode getM = findMethod(cn, "get", "()Ljava/lang/Object;");
        if (valField == null || getM == null) return false;

        valField.access |= Opcodes.ACC_VOLATILE;

        // Rewrite get() with proper volatile double-checked locking:
        //   Object v = this.value;
        //   if (v == null) {
        //       synchronized (this.supplier) {
        //           v = this.value;
        //           if (v == null) {
        //               v = Objects.requireNonNull(this.supplier.get());
        //               this.value = v;
        //           }
        //       }
        //   }
        //   return v;
        getM.instructions.clear();
        getM.tryCatchBlocks.clear();
        if (getM.localVariables != null) getM.localVariables.clear();

        LabelNode lTryStart = new LabelNode();
        LabelNode lTryEnd = new LabelNode();
        LabelNode lCatch = new LabelNode();
        LabelNode lInnerDone = new LabelNode();
        LabelNode lRet = new LabelNode();

        getM.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, null));
        getM.tryCatchBlocks.add(new TryCatchBlockNode(lCatch, lRet, lCatch, null));

        InsnList il = getM.instructions;
        // local 0 = this, local 1 = v, local 2 = lock (supplier), local 3 = ex
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "value", "Ljava/lang/Object;"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lRet));

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "supplier", "Ljava/util/function/Supplier;"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new InsnNode(Opcodes.MONITORENTER));

        il.add(lTryStart);
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "value", "Ljava/lang/Object;"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lInnerDone));

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "supplier", "Ljava/util/function/Supplier;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/function/Supplier", "get", "()Ljava/lang/Object;", true));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Objects", "requireNonNull", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "value", "Ljava/lang/Object;"));

        il.add(lInnerDone);
        il.add(new FrameNode(Opcodes.F_FULL, 3,
            new Object[]{cn.name, "java/lang/Object", "java/util/function/Supplier"}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new InsnNode(Opcodes.MONITOREXIT));
        il.add(lTryEnd);
        il.add(new JumpInsnNode(Opcodes.GOTO, lRet));

        il.add(lCatch);
        il.add(new FrameNode(Opcodes.F_FULL, 3,
            new Object[]{cn.name, "java/lang/Object", "java/util/function/Supplier"}, 1, new Object[]{"java/lang/Throwable"}));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new InsnNode(Opcodes.MONITOREXIT));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new InsnNode(Opcodes.ATHROW));

        il.add(lRet);
        il.add(new FrameNode(Opcodes.F_FULL, 2,
            new Object[]{cn.name, "java/lang/Object"}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new InsnNode(Opcodes.ARETURN));

        getM.maxStack = 2;
        getM.maxLocals = 4;

        st.notes.add("MemoizedSupplier: volatile value + double-checked locking in get()");
        return true;
    }

    private static boolean patchAbstractDomainEntity(ClassNode cn, Stats st) {
        MethodNode onAct = findMethod(cn, "onActivation", "()V");
        MethodNode destroy = findMethod(cn, "destroyDomain", "()V");
        if (onAct == null || destroy == null) return false;

        // 1. Add private ChunkPos oalgo$forcedChunkPos field
        if (!hasField(cn, "oalgo$forcedChunkPos")) {
            cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE, "oalgo$forcedChunkPos",
                "Lnet/minecraft/world/level/ChunkPos;", null, null));
        }

        // 2. Hook addTicketWithRadius in onActivation() via static helper oalgo$trackForcedTicket
        boolean hookedAct = false;
        for (AbstractInsnNode n = onAct.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                && "net/minecraft/server/level/ServerChunkCache".equals(mi.owner)
                && "addTicketWithRadius".equals(mi.name)
                && "(Lnet/minecraft/server/level/TicketType;Lnet/minecraft/world/level/ChunkPos;I)V".equals(mi.desc)) {
                onAct.instructions.insertBefore(mi, new VarInsnNode(Opcodes.ALOAD, 0));
                onAct.instructions.set(mi, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name,
                    "oalgo$trackForcedTicket",
                    "(Lnet/minecraft/server/level/ServerChunkCache;Lnet/minecraft/server/level/TicketType;Lnet/minecraft/world/level/ChunkPos;ILnet/acetheeldritchking/aces_spell_utils/entity/spells/AbstractDomainEntity;)V",
                    false));
                hookedAct = true;
                break;
            }
        }
        if (!hookedAct) return false;

        // 3. Call this.oalgo$releaseForcedTicket() at start of destroyDomain()
        InsnList rel = new InsnList();
        rel.add(new VarInsnNode(Opcodes.ALOAD, 0));
        rel.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name, "oalgo$releaseForcedTicket", "()V", false));
        destroy.instructions.insert(rel);

        // 4. Add oalgo$trackForcedTicket static helper
        if (!hasMethod(cn, "oalgo$trackForcedTicket",
            "(Lnet/minecraft/server/level/ServerChunkCache;Lnet/minecraft/server/level/TicketType;Lnet/minecraft/world/level/ChunkPos;ILnet/acetheeldritchking/aces_spell_utils/entity/spells/AbstractDomainEntity;)V")) {
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                "oalgo$trackForcedTicket",
                "(Lnet/minecraft/server/level/ServerChunkCache;Lnet/minecraft/server/level/TicketType;Lnet/minecraft/world/level/ChunkPos;ILnet/acetheeldritchking/aces_spell_utils/entity/spells/AbstractDomainEntity;)V",
                null, null);
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name, "oalgo$releaseForcedTicket", "()V", false));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            h.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "oalgo$forcedChunkPos",
                "Lnet/minecraft/world/level/ChunkPos;"));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                "net/minecraft/server/level/ServerChunkCache", "addTicketWithRadius",
                "(Lnet/minecraft/server/level/TicketType;Lnet/minecraft/world/level/ChunkPos;I)V", false));
            h.instructions.add(new InsnNode(Opcodes.RETURN));
            h.maxStack = 4;
            h.maxLocals = 5;
            cn.methods.add(h);
        }

        // 5. Add oalgo$releaseForcedTicket instance helper
        if (!hasMethod(cn, "oalgo$releaseForcedTicket", "()V")) {
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC,
                "oalgo$releaseForcedTicket", "()V", null, null);
            LabelNode lDone = new LabelNode();
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "oalgo$forcedChunkPos",
                "Lnet/minecraft/world/level/ChunkPos;"));
            h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            h.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lDone));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
            h.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "oalgo$forcedChunkPos",
                "Lnet/minecraft/world/level/ChunkPos;"));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "level",
                "()Lnet/minecraft/world/level/Level;", false));
            h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            h.instructions.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/server/level/ServerLevel"));
            h.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lDone));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            h.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/server/level/ServerLevel"));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                "net/minecraft/server/level/ServerLevel", "getChunkSource",
                "()Lnet/minecraft/server/level/ServerChunkCache;", false));
            h.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC,
                "net/minecraft/server/level/TicketType", "FORCED", "Lnet/minecraft/server/level/TicketType;"));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            h.instructions.add(new IntInsnNode(Opcodes.BIPUSH, 20));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                "net/minecraft/server/level/ServerChunkCache", "removeTicketWithRadius",
                "(Lnet/minecraft/server/level/TicketType;Lnet/minecraft/world/level/ChunkPos;I)V", false));
            h.instructions.add(lDone);
            h.instructions.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{cn.name}, 0, new Object[]{}));
            h.instructions.add(new InsnNode(Opcodes.RETURN));
            h.maxStack = 4;
            h.maxLocals = 3;
            cn.methods.add(h);
        }

        // 6. Add remove(Entity$RemovalReason)V override (or hook if present)
        MethodNode rem = findMethod(cn, "remove", "(Lnet/minecraft/world/entity/Entity$RemovalReason;)V");
        if (rem == null) {
            rem = new MethodNode(Opcodes.ACC_PUBLIC, "remove",
                "(Lnet/minecraft/world/entity/Entity$RemovalReason;)V", null, null);
            rem.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            rem.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name, "oalgo$releaseForcedTicket", "()V", false));
            rem.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            rem.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            rem.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL,
                "net/minecraft/world/entity/Entity", "remove",
                "(Lnet/minecraft/world/entity/Entity$RemovalReason;)V", false));
            rem.instructions.add(new InsnNode(Opcodes.RETURN));
            rem.maxStack = 2;
            rem.maxLocals = 2;
            cn.methods.add(rem);
        } else {
            InsnList pre = new InsnList();
            pre.add(new VarInsnNode(Opcodes.ALOAD, 0));
            pre.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name, "oalgo$releaseForcedTicket", "()V", false));
            rem.instructions.insert(pre);
        }

        st.notes.add("AbstractDomainEntity: release TicketType.FORCED radius-20 chunk ticket in destroyDomain & remove");
        return true;
    }

    private static boolean patchSummonManager(ClassNode cn, Stats st) {
        boolean any = false;

        // 1. Move IronsDataStorage.INSTANCE.setDirty() inside if (savedSummons != null) in onSummonerLogin
        MethodNode onLogin = findMethod(cn, "onSummonerLogin",
            "(Lnet/neoforged/neoforge/event/entity/EntityJoinLevelEvent;)V");
        if (onLogin != null) {
            AbstractInsnNode getInst = null;
            AbstractInsnNode callDirty = null;
            AbstractInsnNode ifNull3 = null;
            for (AbstractInsnNode n = onLogin.instructions.getFirst(); n != null; n = n.getNext()) {
                if (callDirty == null && n instanceof MethodInsnNode mi
                    && "io/redspace/ironsspellbooks/data/IronsDataStorage".equals(mi.owner)
                    && "setDirty".equals(mi.name) && "()V".equals(mi.desc)) {
                    AbstractInsnNode p = prevReal(mi);
                    if (p instanceof FieldInsnNode fi
                        && "io/redspace/ironsspellbooks/data/IronsDataStorage".equals(fi.owner)
                        && "INSTANCE".equals(fi.name)) {
                        getInst = fi;
                        callDirty = mi;
                    }
                }
                if (callDirty != null && ifNull3 == null && n instanceof JumpInsnNode ji
                    && ji.getOpcode() == Opcodes.IFNULL) {
                    AbstractInsnNode p = prevReal(ji);
                    if (p instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 3) {
                        ifNull3 = ji;
                        break;
                    }
                }
            }
            if (getInst != null && callDirty != null && ifNull3 != null) {
                onLogin.instructions.remove(getInst);
                onLogin.instructions.remove(callDirty);
                InsnList move = new InsnList();
                move.add(new FieldInsnNode(Opcodes.GETSTATIC,
                    "io/redspace/ironsspellbooks/data/IronsDataStorage", "INSTANCE",
                    "Lio/redspace/ironsspellbooks/data/IronsDataStorage;"));
                move.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                    "io/redspace/ironsspellbooks/data/IronsDataStorage", "setDirty", "()V", false));
                onLogin.instructions.insert(ifNull3, move);
                st.notes.add("SummonManager.onSummonerLogin: move IronsDataStorage.setDirty() inside savedSummons!=null");
                any = true;
            }
        }

        // 2. Replace Streams.of(server.getAllLevels()).map().filter().findFirst().orElse(null) in levelTick
        MethodNode levelTick = findMethod(cn, "levelTick",
            "(Lnet/neoforged/neoforge/event/tick/ServerTickEvent$Post;)V");
        if (levelTick != null) {
            AbstractInsnNode startNode = null;
            AbstractInsnNode endNode = null;
            for (AbstractInsnNode n = levelTick.instructions.getFirst(); n != null; n = n.getNext()) {
                if (startNode == null && n instanceof MethodInsnNode mi
                    && "net/minecraft/server/MinecraftServer".equals(mi.owner)
                    && "getAllLevels".equals(mi.name)) {
                    AbstractInsnNode p = prevReal(mi);
                    if (p instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 1) {
                        startNode = vi;
                    }
                }
                if (startNode != null && n instanceof TypeInsnNode ti
                    && ti.getOpcode() == Opcodes.CHECKCAST
                    && "net/minecraft/world/entity/Entity".equals(ti.desc)) {
                    endNode = ti;
                    break;
                }
            }
            if (startNode != null && endNode != null) {
                InsnList rep = new InsnList();
                rep.add(new VarInsnNode(Opcodes.ALOAD, 1));
                rep.add(new VarInsnNode(Opcodes.ALOAD, 4));
                rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$findEntity",
                    "(Lnet/minecraft/server/MinecraftServer;Ljava/util/UUID;)Lnet/minecraft/world/entity/Entity;",
                    false));
                levelTick.instructions.insertBefore(startNode, rep);
                AbstractInsnNode cur = startNode;
                while (cur != null) {
                    AbstractInsnNode next = cur.getNext();
                    levelTick.instructions.remove(cur);
                    if (cur == endNode) break;
                    cur = next;
                }
                if (!hasMethod(cn, "oalgo$findEntity",
                    "(Lnet/minecraft/server/MinecraftServer;Ljava/util/UUID;)Lnet/minecraft/world/entity/Entity;")) {
                    MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                        "oalgo$findEntity",
                        "(Lnet/minecraft/server/MinecraftServer;Ljava/util/UUID;)Lnet/minecraft/world/entity/Entity;",
                        null, null);
                    LabelNode lLoop = new LabelNode();
                    LabelNode lDone = new LabelNode();
                    h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                        "net/minecraft/server/MinecraftServer", "getAllLevels", "()Ljava/lang/Iterable;", false));
                    h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE,
                        "java/lang/Iterable", "iterator", "()Ljava/util/Iterator;", true));
                    h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
                    h.instructions.add(lLoop);
                    h.instructions.add(new FrameNode(Opcodes.F_FULL, 3,
                        new Object[]{"net/minecraft/server/MinecraftServer", "java/util/UUID", "java/util/Iterator"},
                        0, new Object[]{}));
                    h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
                    h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
                    h.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lDone));
                    h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
                    h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
                    h.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/server/level/ServerLevel"));
                    h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                    h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                        "net/minecraft/server/level/ServerLevel", "getEntity",
                        "(Ljava/util/UUID;)Lnet/minecraft/world/entity/Entity;", false));
                    h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
                    h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
                    h.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lLoop));
                    h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
                    h.instructions.add(new InsnNode(Opcodes.ARETURN));
                    h.instructions.add(lDone);
                    h.instructions.add(new FrameNode(Opcodes.F_FULL, 3,
                        new Object[]{"net/minecraft/server/MinecraftServer", "java/util/UUID", "java/util/Iterator"},
                        0, new Object[]{}));
                    h.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
                    h.instructions.add(new InsnNode(Opcodes.ARETURN));
                    h.maxStack = 2;
                    h.maxLocals = 4;
                    cn.methods.add(h);
                }
                st.notes.add("SummonManager.levelTick: Streams.of(getAllLevels()) -> zero-alloc loop");
                any = true;
            }
        }
        return any;
    }

    private static boolean patchCameraShakeManager(ClassNode cn, Stats st) {
        boolean any = false;

        // 1. Null-guard removeCameraShake & removeClientCameraShake
        for (String mname : new String[]{"removeCameraShake", "removeClientCameraShake"}) {
            MethodNode mn = findMethod(cn, mname, "(Lio/redspace/ironsspellbooks/api/util/CameraShakeData;)V");
            if (mn != null) {
                LabelNode lOk = new LabelNode();
                InsnList pre = new InsnList();
                pre.add(new VarInsnNode(Opcodes.ALOAD, 0));
                pre.add(new JumpInsnNode(Opcodes.IFNONNULL, lOk));
                pre.add(new InsnNode(Opcodes.RETURN));
                pre.add(lOk);
                pre.add(new FrameNode(Opcodes.F_FULL, 1,
                    new Object[]{"io/redspace/ironsspellbooks/api/util/CameraShakeData"}, 0, new Object[]{}));
                mn.instructions.insert(pre);
                any = true;
            }
        }

        // 2. Early-return in handleCameraShake(ClientTickEvent$Post) when clientCameraShakeData.isEmpty()
        MethodNode tickM = findMethod(cn, "handleCameraShake",
            "(Lnet/neoforged/neoforge/client/event/ClientTickEvent$Post;)V");
        if (tickM != null) {
            LabelNode lNonEmpty = new LabelNode();
            InsnList pre = new InsnList();
            pre.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "clientCameraShakeData", "Ljava/util/ArrayList;"));
            pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "isEmpty", "()Z", false));
            pre.add(new JumpInsnNode(Opcodes.IFEQ, lNonEmpty));
            pre.add(new InsnNode(Opcodes.RETURN));
            pre.add(lNonEmpty);
            pre.add(new FrameNode(Opcodes.F_FULL, 1,
                new Object[]{"net/neoforged/neoforge/client/event/ClientTickEvent$Post"}, 0, new Object[]{}));
            tickM.instructions.insert(pre);
            any = true;
        }

        // 3. Replace Stream.filter().sorted().toList().get(0) in handleCameraShake(ViewportEvent$ComputeCameraAngles)
        MethodNode camM = findMethod(cn, "handleCameraShake",
            "(Lnet/neoforged/neoforge/client/event/ViewportEvent$ComputeCameraAngles;)V");
        if (camM != null) {
            AbstractInsnNode astore1 = null;
            AbstractInsnNode astore3 = null;
            for (AbstractInsnNode n = camM.instructions.getFirst(); n != null; n = n.getNext()) {
                if (astore1 == null && n instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ASTORE && vi.var == 1) {
                    astore1 = vi;
                }
                if (astore1 != null && n instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ASTORE && vi.var == 3) {
                    astore3 = vi;
                    break;
                }
            }
            if (astore1 != null && astore3 != null) {
                // Remove everything strictly after astore1 up to and including astore3
                AbstractInsnNode cur = astore1.getNext();
                while (cur != null) {
                    AbstractInsnNode next = cur.getNext();
                    camM.instructions.remove(cur);
                    if (cur == astore3) break;
                    cur = next;
                }
                if (camM.localVariables != null) {
                    camM.localVariables.removeIf(lv -> lv.index == 2);
                }
                // Insert:
                //   List local2 = null; // keeps slot 2 typed for downstream F_APPEND frames!
                //   CameraShakeData local3 = oalgo$findClosestShake(player);
                //   if (local3 == null) return;
                LabelNode lHasShake = new LabelNode();
                InsnList rep = new InsnList();
                rep.add(new InsnNode(Opcodes.ACONST_NULL));
                rep.add(new VarInsnNode(Opcodes.ASTORE, 2));
                rep.add(new VarInsnNode(Opcodes.ALOAD, 1));
                rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$findClosestShake",
                    "(Lnet/minecraft/world/entity/Entity;)Lio/redspace/ironsspellbooks/api/util/CameraShakeData;",
                    false));
                rep.add(new VarInsnNode(Opcodes.ASTORE, 3));
                rep.add(new VarInsnNode(Opcodes.ALOAD, 3));
                rep.add(new JumpInsnNode(Opcodes.IFNONNULL, lHasShake));
                rep.add(new InsnNode(Opcodes.RETURN));
                rep.add(lHasShake);
                // Keep exact locals [event, entity, java/util/List] BEFORE downstream F_APPEND [CameraShakeData, Vec3, float]?
                // Wait: downstream F_APPEND at offset 113 expects locals 0,1,2 before it and appends 3,4,5!
                // So convert downstream F_APPEND after lHasShake to explicit F_FULL with locals 0..5!
                rep.add(new FrameNode(Opcodes.F_FULL, 4,
                    new Object[]{
                        "net/neoforged/neoforge/client/event/ViewportEvent$ComputeCameraAngles",
                        "net/minecraft/world/entity/Entity",
                        "java/util/List",
                        "io/redspace/ironsspellbooks/api/util/CameraShakeData"
                    }, 0, new Object[]{}));
                camM.instructions.insert(astore1, rep);

                // Upgrade the first F_APPEND after lHasShake (originally offset 113: append CameraShakeData, Vec3, float)
                // to explicit F_FULL with locals 0..5 so it doesn't double-append CameraShakeData!
                for (AbstractInsnNode n = lHasShake.getNext(); n != null; n = n.getNext()) {
                    if (n instanceof FrameNode fn && fn.type == Opcodes.F_APPEND) {
                        camM.instructions.set(fn, new FrameNode(Opcodes.F_FULL, 6,
                            new Object[]{
                                "net/neoforged/neoforge/client/event/ViewportEvent$ComputeCameraAngles",
                                "net/minecraft/world/entity/Entity",
                                "java/util/List",
                                "io/redspace/ironsspellbooks/api/util/CameraShakeData",
                                "net/minecraft/world/phys/Vec3",
                                Opcodes.FLOAT
                            }, 0, new Object[]{}));
                        break;
                    }
                }

                // Emit oalgo$findClosestShake(Entity)CameraShakeData
                if (!hasMethod(cn, "oalgo$findClosestShake",
                    "(Lnet/minecraft/world/entity/Entity;)Lio/redspace/ironsspellbooks/api/util/CameraShakeData;")) {
                    MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                        "oalgo$findClosestShake",
                        "(Lnet/minecraft/world/entity/Entity;)Lio/redspace/ironsspellbooks/api/util/CameraShakeData;",
                        null, null);
                    // locals: 0=entity, 1=list, 2=dim(ResourceKey), 3=pos(Vec3), 4=best(CameraShakeData),
                    //         5=bestDist(double 5-6), 7=i, 8=n, 9=d(CameraShakeData), 10=dist(double 10-11)
                    Object[] loopLocals = new Object[]{
                        "net/minecraft/world/entity/Entity",
                        "java/util/ArrayList",
                        "net/minecraft/resources/ResourceKey",
                        "net/minecraft/world/phys/Vec3",
                        "io/redspace/ironsspellbooks/api/util/CameraShakeData",
                        Opcodes.DOUBLE,
                        Opcodes.INTEGER,
                        Opcodes.INTEGER
                    };
                    LabelNode lLoop = new LabelNode();
                    LabelNode lNext = new LabelNode();
                    LabelNode lDone = new LabelNode();

                    h.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "clientCameraShakeData", "Ljava/util/ArrayList;"));
                    h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
                    h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/Entity", "level", "()Lnet/minecraft/world/level/Level;", false));
                    h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "dimension", "()Lnet/minecraft/resources/ResourceKey;", false));
                    h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
                    h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/Entity", "position", "()Lnet/minecraft/world/phys/Vec3;", false));
                    h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
                    h.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
                    h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 4));
                    h.instructions.add(new LdcInsnNode(Double.valueOf(Double.POSITIVE_INFINITY)));
                    h.instructions.add(new VarInsnNode(Opcodes.DSTORE, 5));
                    h.instructions.add(new InsnNode(Opcodes.ICONST_0));
                    h.instructions.add(new VarInsnNode(Opcodes.ISTORE, 7));
                    h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                    h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "size", "()I", false));
                    h.instructions.add(new VarInsnNode(Opcodes.ISTORE, 8));

                    h.instructions.add(lLoop);
                    h.instructions.add(new FrameNode(Opcodes.F_FULL, loopLocals.length, loopLocals, 0, new Object[]{}));
                    h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 7));
                    h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 8));
                    h.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));

                    h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                    h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 7));
                    h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "get", "(I)Ljava/lang/Object;", false));
                    h.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "io/redspace/ironsspellbooks/api/util/CameraShakeData"));
                    h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 9));
                    h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 9));
                    h.instructions.add(new FieldInsnNode(Opcodes.GETFIELD,
                        "io/redspace/ironsspellbooks/api/util/CameraShakeData", "dimension",
                        "Lnet/minecraft/resources/ResourceKey;"));
                    h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
                    h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Object", "equals", "(Ljava/lang/Object;)Z", false));
                    h.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lNext));

                    h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 9));
                    h.instructions.add(new FieldInsnNode(Opcodes.GETFIELD,
                        "io/redspace/ironsspellbooks/api/util/CameraShakeData", "origin",
                        "Lnet/minecraft/world/phys/Vec3;"));
                    h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
                    h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                        "net/minecraft/world/phys/Vec3", "distanceToSqr", "(Lnet/minecraft/world/phys/Vec3;)D", false));
                    h.instructions.add(new VarInsnNode(Opcodes.DSTORE, 10));
                    h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
                    LabelNode lUpdate = new LabelNode();
                    h.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lUpdate));
                    h.instructions.add(new VarInsnNode(Opcodes.DLOAD, 10));
                    h.instructions.add(new VarInsnNode(Opcodes.DLOAD, 5));
                    h.instructions.add(new InsnNode(Opcodes.DCMPG));
                    h.instructions.add(new JumpInsnNode(Opcodes.IFGE, lNext));

                    h.instructions.add(lUpdate);
                    Object[] updLocals = new Object[]{
                        "net/minecraft/world/entity/Entity",
                        "java/util/ArrayList",
                        "net/minecraft/resources/ResourceKey",
                        "net/minecraft/world/phys/Vec3",
                        "io/redspace/ironsspellbooks/api/util/CameraShakeData",
                        Opcodes.DOUBLE,
                        Opcodes.INTEGER,
                        Opcodes.INTEGER,
                        "io/redspace/ironsspellbooks/api/util/CameraShakeData",
                        Opcodes.DOUBLE
                    };
                    h.instructions.add(new FrameNode(Opcodes.F_FULL, updLocals.length, updLocals, 0, new Object[]{}));
                    h.instructions.add(new VarInsnNode(Opcodes.DLOAD, 10));
                    h.instructions.add(new VarInsnNode(Opcodes.DSTORE, 5));
                    h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 9));
                    h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 4));

                    h.instructions.add(lNext);
                    h.instructions.add(new FrameNode(Opcodes.F_FULL, loopLocals.length, loopLocals, 0, new Object[]{}));
                    h.instructions.add(new IincInsnNode(7, 1));
                    h.instructions.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

                    h.instructions.add(lDone);
                    h.instructions.add(new FrameNode(Opcodes.F_FULL, loopLocals.length, loopLocals, 0, new Object[]{}));
                    h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
                    h.instructions.add(new InsnNode(Opcodes.ARETURN));
                    h.maxStack = 4;
                    h.maxLocals = 12;
                    cn.methods.add(h);
                }
                any = true;
            }
        }

        if (any) {
            st.notes.add("CameraShakeManager: null-guards + ClientTick empty fast-path + zero-alloc render closest-shake loop");
        }
        return any;
    }

    private static boolean patchPortalFrameBlockEntity(ClassNode cn, Stats st) {
        boolean any = false;

        // 1. teleport(Entity): null-guard portalData (slot 4) after getPortalData -> jump to existing return label
        MethodNode tp = findMethod(cn, "teleport", "(Lnet/minecraft/world/entity/Entity;)V");
        if (tp != null) {
            LabelNode retLabel = null;
            AbstractInsnNode astore4 = null;
            for (AbstractInsnNode n = tp.instructions.getFirst(); n != null; n = n.getNext()) {
                if (retLabel == null && n instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFEQ) {
                    retLabel = ji.label;
                }
                if (n instanceof MethodInsnNode mi && "getPortalData".equals(mi.name)) {
                    AbstractInsnNode nx = nextReal(mi);
                    if (nx instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ASTORE && vi.var == 4) {
                        astore4 = vi;
                        break;
                    }
                }
            }
            if (retLabel != null && astore4 != null) {
                InsnList g = new InsnList();
                g.add(new VarInsnNode(Opcodes.ALOAD, 4));
                g.add(new JumpInsnNode(Opcodes.IFNULL, retLabel));
                tp.instructions.insert(astore4, g);
                any = true;
            }
        }

        // 2. ifOtherPortalFramePresent(Consumer): guard dimension.isLoaded(otherBlockPos) right after `aload 7; ifnull L125`
        MethodNode ifOther = findMethod(cn, "ifOtherPortalFramePresent", "(Ljava/util/function/Consumer;)V");
        if (ifOther != null) {
            for (AbstractInsnNode n = ifOther.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFNULL) {
                    AbstractInsnNode p = prevReal(ji);
                    if (p instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 7) {
                        InsnList g = new InsnList();
                        g.add(new VarInsnNode(Opcodes.ALOAD, 7));
                        g.add(new VarInsnNode(Opcodes.ALOAD, 8));
                        g.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                            "net/minecraft/server/level/ServerLevel", "isLoaded", "(Lnet/minecraft/core/BlockPos;)Z", false));
                        g.add(new JumpInsnNode(Opcodes.IFEQ, ji.label));
                        ifOther.instructions.insert(ji, g);
                        any = true;
                        break;
                    }
                }
            }
        }

        if (any) {
            st.notes.add("PortalFrameBlockEntity: null-guard portalData in teleport() + isLoaded() guard in ifOtherPortalFramePresent()");
        }
        return any;
    }

    private static boolean patchIronsServerConfigCalls(ClassNode cn, String onlyMethod, Stats st) {
        int replaced = 0;
        for (MethodNode mn : cn.methods) {
            if (onlyMethod != null && !onlyMethod.equals(mn.name)) continue;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; ) {
                AbstractInsnNode next = n.getNext();
                if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && mi.owner.startsWith("net/neoforged/neoforge/common/ModConfigSpec$")
                    && "get".equals(mi.name)
                    && "()Ljava/lang/Object;".equals(mi.desc)) {
                    AbstractInsnNode p = prevReal(mi);
                    if (p instanceof FieldInsnNode fi
                        && fi.getOpcode() == Opcodes.GETSTATIC
                        && "io/redspace/ironsspellbooks/config/ServerConfigs".equals(fi.owner)) {
                        mn.instructions.set(mi, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name,
                            "oalgo$safeServerConfigGet",
                            "(Lnet/neoforged/neoforge/common/ModConfigSpec$ConfigValue;)Ljava/lang/Object;", false));
                        replaced++;
                    }
                }
                n = next;
            }
        }
        if (replaced == 0) return false;

        if (!hasMethod(cn, "oalgo$safeServerConfigGet",
            "(Lnet/neoforged/neoforge/common/ModConfigSpec$ConfigValue;)Ljava/lang/Object;")) {
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                "oalgo$safeServerConfigGet",
                "(Lnet/neoforged/neoforge/common/ModConfigSpec$ConfigValue;)Ljava/lang/Object;", null, null);
            LabelNode lDef = new LabelNode();
            h.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC,
                "io/redspace/ironsspellbooks/config/ServerConfigs", "SPEC",
                "Lnet/neoforged/neoforge/common/ModConfigSpec;"));
            h.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lDef));
            h.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC,
                "io/redspace/ironsspellbooks/config/ServerConfigs", "SPEC",
                "Lnet/neoforged/neoforge/common/ModConfigSpec;"));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                "net/neoforged/neoforge/common/ModConfigSpec", "isLoaded", "()Z", false));
            h.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lDef));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                "net/neoforged/neoforge/common/ModConfigSpec$ConfigValue", "get", "()Ljava/lang/Object;", false));
            h.instructions.add(new InsnNode(Opcodes.ARETURN));
            h.instructions.add(lDef);
            h.instructions.add(new FrameNode(Opcodes.F_FULL, 1,
                new Object[]{"net/neoforged/neoforge/common/ModConfigSpec$ConfigValue"}, 0, new Object[]{}));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                "net/neoforged/neoforge/common/ModConfigSpec$ConfigValue", "getDefault", "()Ljava/lang/Object;", false));
            h.instructions.add(new InsnNode(Opcodes.ARETURN));
            h.maxStack = 2;
            h.maxLocals = 1;
            cn.methods.add(h);
        }

        String shortCls = cn.name.substring(cn.name.lastIndexOf('/') + 1);
        st.notes.add(shortCls + ": guard " + replaced + "x ServerConfigs.*.get() with SPEC.isLoaded()");
        return true;
    }

    private static boolean patchPlayerRecasts(ClassNode cn, Stats st) {
        MethodNode mn = findMethod(cn, "tickRecasts", "()V");
        if (mn == null) return false;

        mn.instructions.clear();
        if (mn.localVariables != null) mn.localVariables.clear();

        LabelNode lLoop = new LabelNode();
        LabelNode lDone = new LabelNode();

        InsnList il = mn.instructions;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "recastLookup", "Ljava/util/Map;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "isEmpty", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFNE, lDone));

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "recastLookup", "Ljava/util/Map;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "values", "()Ljava/util/Collection;", true));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));

        il.add(lLoop);
        il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{cn.name, "java/util/Iterator"}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lDone));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "io/redspace/ironsspellbooks/capabilities/magic/RecastInstance"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new FieldInsnNode(Opcodes.GETFIELD,
            "io/redspace/ironsspellbooks/capabilities/magic/RecastInstance", "remainingTicks", "I"));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.ISUB));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD,
            "io/redspace/ironsspellbooks/capabilities/magic/RecastInstance", "remainingTicks", "I"));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

        il.add(lDone);
        il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{cn.name}, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.RETURN));

        mn.maxStack = 3;
        mn.maxLocals = 2;
        st.notes.add("PlayerRecasts.tickRecasts: values().stream().toList().forEach() -> direct loop");
        return true;
    }

    private static boolean patchSoulFireHooks(ClassNode cn, Stats st) {
        MethodNode mn = findMethod(cn, "flush", "(Lnet/neoforged/neoforge/event/tick/ServerTickEvent$Post;)V");
        if (mn == null) return false;

        LabelNode lNonEmpty = new LabelNode();
        InsnList pre = new InsnList();
        pre.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "ENTITIES_TO_SYNC", "Ljava/util/Set;"));
        pre.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "isEmpty", "()Z", true));
        pre.add(new JumpInsnNode(Opcodes.IFEQ, lNonEmpty));
        pre.add(new InsnNode(Opcodes.RETURN));
        pre.add(lNonEmpty);
        pre.add(new FrameNode(Opcodes.F_FULL, 1,
            new Object[]{"net/neoforged/neoforge/event/tick/ServerTickEvent$Post"}, 0, new Object[]{}));
        mn.instructions.insert(pre);

        st.notes.add("SoulFireHooks.flush: early-return when ENTITIES_TO_SYNC is empty");
        return true;
    }

    private static boolean patchAzAutoGlowingLayer(ClassNode cn, Stats st) {
        MethodNode orig = findMethod(cn, "overridesDetermineRenderType", "(Ljava/lang/Class;)Z");
        if (orig == null) return false;
        if (hasMethod(cn, "oalgo$overridesDetermineRenderTypeUncached", "(Ljava/lang/Class;)Z")) return false;

        // Rename original reflection loop untouched
        orig.name = "oalgo$overridesDetermineRenderTypeUncached";

        // Add static final ConcurrentHashMap cache field
        if (!hasField(cn, "oalgo$overrideCache")) {
            cn.fields.add(new FieldNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
                "oalgo$overrideCache", "Ljava/util/concurrent/ConcurrentHashMap;", null, null));
        }

        // Init in <clinit>
        MethodNode clinit = findMethod(cn, "<clinit>", "()V");
        InsnList initMap = new InsnList();
        initMap.add(new TypeInsnNode(Opcodes.NEW, "java/util/concurrent/ConcurrentHashMap"));
        initMap.add(new InsnNode(Opcodes.DUP));
        initMap.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/concurrent/ConcurrentHashMap", "<init>", "()V", false));
        initMap.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "oalgo$overrideCache", "Ljava/util/concurrent/ConcurrentHashMap;"));
        if (clinit == null) {
            clinit = new MethodNode(Opcodes.ACC_STATIC, "<clinit>", "()V", null, null);
            clinit.instructions.add(initMap);
            clinit.instructions.add(new InsnNode(Opcodes.RETURN));
            clinit.maxStack = 2;
            clinit.maxLocals = 0;
            cn.methods.add(clinit);
        } else {
            clinit.instructions.insert(initMap);
        }

        // Emit cached wrapper overridesDetermineRenderType(Class)Z
        MethodNode wrap = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            "overridesDetermineRenderType", "(Ljava/lang/Class;)Z", null, null);
        LabelNode lNonNull = new LabelNode();
        LabelNode lMiss = new LabelNode();
        InsnList il = wrap.instructions;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lNonNull));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));
        il.add(lNonNull);
        il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{"java/lang/Class"}, 0, new Object[]{}));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$overrideCache", "Ljava/util/concurrent/ConcurrentHashMap;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/concurrent/ConcurrentHashMap", "get",
            "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Boolean"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lMiss));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Boolean", "booleanValue", "()Z", false));
        il.add(new InsnNode(Opcodes.IRETURN));
        il.add(lMiss);
        il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{"java/lang/Class", "java/lang/Boolean"}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$overridesDetermineRenderTypeUncached",
            "(Ljava/lang/Class;)Z", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 2));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$overrideCache", "Ljava/util/concurrent/ConcurrentHashMap;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Boolean", "valueOf", "(Z)Ljava/lang/Boolean;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/concurrent/ConcurrentHashMap", "put",
            "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new InsnNode(Opcodes.IRETURN));
        wrap.maxStack = 3;
        wrap.maxLocals = 3;
        cn.methods.add(wrap);

        st.notes.add("AzAutoGlowingLayer.overridesDetermineRenderType: memoize reflection walk in ConcurrentHashMap");
        return true;
    }

    // =========================================================================
    // 3. Curios-Suite-26.4.jar
    // =========================================================================

    private static boolean patchCuriosCommonEvents(ClassNode cn, Stats st) {
        boolean any = false;

        // 1. tick(EntityTickEvent$Post): check LivingEntity FIRST + use getCuriosInventoryOrNull directly
        MethodNode tickM = findMethod(cn, "tick", "(Lnet/neoforged/neoforge/event/tick/EntityTickEvent$Post;)V");
        if (tickM != null) {
            tickM.instructions.clear();
            if (tickM.localVariables != null) tickM.localVariables.clear();

            LabelNode lServerOk = new LabelNode();
            LabelNode lAfterMenu = new LabelNode();
            LabelNode lDone = new LabelNode();

            InsnList il = tickM.instructions;
            // Entity e = evt.getEntity();
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                "net/neoforged/neoforge/event/tick/EntityTickEvent$Post", "getEntity",
                "()Lnet/minecraft/world/entity/Entity;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            // if (!(e instanceof LivingEntity)) return;
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/world/entity/LivingEntity"));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lDone));
            // MinecraftServer server = ServerLifecycleHooks.getCurrentServer();
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC,
                "net/neoforged/neoforge/server/ServerLifecycleHooks", "getCurrentServer",
                "()Lnet/minecraft/server/MinecraftServer;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lServerOk));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                "net/minecraft/server/MinecraftServer", "isDedicatedServer", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lServerOk));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC,
                "top/theillusivec4/curios/common/data/CuriosSlotResources", "CLIENT",
                "Ltop/theillusivec4/curios/common/data/CuriosSlotResources;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                "top/theillusivec4/curios/common/data/CuriosSlotResources", "getSlots", "()Ljava/util/Map;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "isEmpty", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFNE, lDone));

            il.add(lServerOk);
            il.add(new FrameNode(Opcodes.F_FULL, 4,
                new Object[]{cn.name, "net/neoforged/neoforge/event/tick/EntityTickEvent$Post",
                    "net/minecraft/world/entity/Entity", "net/minecraft/server/MinecraftServer"},
                0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/entity/LivingEntity"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));

            // if (livingEntity instanceof Player p && p.containerMenu instanceof CuriosMenu cm) cm.checkQuickMove();
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/world/entity/player/Player"));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lAfterMenu));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/entity/player/Player"));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/world/entity/player/Player",
                "containerMenu", "Lnet/minecraft/world/inventory/AbstractContainerMenu;"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new TypeInsnNode(Opcodes.INSTANCEOF, "top/theillusivec4/curios/common/inventory/container/CuriosMenu"));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lAfterMenu));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "top/theillusivec4/curios/common/inventory/container/CuriosMenu"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                "top/theillusivec4/curios/common/inventory/container/CuriosMenu", "checkQuickMove", "()V", false));

            il.add(lAfterMenu);
            il.add(new FrameNode(Opcodes.F_FULL, 5,
                new Object[]{cn.name, "net/neoforged/neoforge/event/tick/EntityTickEvent$Post",
                    "net/minecraft/world/entity/Entity", "net/minecraft/server/MinecraftServer",
                    "net/minecraft/world/entity/LivingEntity"},
                0, new Object[]{}));
            // ICuriosItemHandler h = CuriosApi.getCuriosInventoryOrNull(livingEntity);
            // if (h != null) lambda$tick$0(livingEntity, h);
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "top/theillusivec4/curios/api/CuriosApi",
                "getCuriosInventoryOrNull",
                "(Lnet/minecraft/world/entity/LivingEntity;)Ltop/theillusivec4/curios/api/type/capability/ICuriosItemHandler;",
                false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 6));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lDone));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "lambda$tick$0",
                "(Lnet/minecraft/world/entity/LivingEntity;Ltop/theillusivec4/curios/api/type/capability/ICuriosItemHandler;)V",
                false));

            il.add(lDone);
            il.add(new FrameNode(Opcodes.F_FULL, 2,
                new Object[]{cn.name, "net/neoforged/neoforge/event/tick/EntityTickEvent$Post"},
                0, new Object[]{}));
            il.add(new InsnNode(Opcodes.RETURN));
            tickM.maxStack = 2;
            tickM.maxLocals = 7;
            any = true;
        }

        // 2. lambda$tick$0: defer SlotContext & Optional<ICurio> out of hot empty/unchanged slots,
        //    use CuriosApi.getCurioOrNull + direct curioTick, and skip empty-to-empty ItemStack.matches.
        MethodNode ltick = findMethod(cn, "lambda$tick$0",
            "(Lnet/minecraft/world/entity/LivingEntity;Ltop/theillusivec4/curios/api/type/capability/ICuriosItemHandler;)V");
        if (ltick != null) {
            AbstractInsnNode istore12 = null;
            AbstractInsnNode ifPresentCurioTick = null;
            AbstractInsnNode matches1 = null;
            AbstractInsnNode ifne1 = null;
            AbstractInsnNode matches2 = null;
            AbstractInsnNode ifne2 = null;

            for (AbstractInsnNode n = ltick.instructions.getFirst(); n != null; n = n.getNext()) {
                if (istore12 == null && n instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ISTORE && vi.var == 12) {
                    istore12 = vi;
                }
                if (istore12 != null && ifPresentCurioTick == null && n instanceof MethodInsnNode mi
                    && "java/util/Optional".equals(mi.owner) && "ifPresent".equals(mi.name)) {
                    ifPresentCurioTick = mi;
                }
                if (n instanceof MethodInsnNode mi
                    && "net/minecraft/world/item/ItemStack".equals(mi.owner)
                    && "matches".equals(mi.name)) {
                    AbstractInsnNode nx = nextReal(mi);
                    if (nx instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFNE) {
                        if (matches1 == null) {
                            matches1 = mi;
                            ifne1 = ji;
                        } else if (matches2 == null) {
                            matches2 = mi;
                            ifne2 = ji;
                        }
                    }
                }
            }

            if (istore12 != null && ifPresentCurioTick != null && matches1 != null && ifne1 instanceof JumpInsnNode ji1
                && matches2 != null && ifne2 instanceof JumpInsnNode ji2) {
                // Find the label right after ifPresentCurioTick (original offset 262)
                AbstractInsnNode l262 = ifPresentCurioTick.getNext();
                while (l262 != null && !(l262 instanceof LabelNode)) {
                    l262 = l262.getNext();
                }
                if (l262 instanceof LabelNode label262) {
                    // Delete everything strictly between istore12 and label262
                    AbstractInsnNode cur = istore12.getNext();
                    while (cur != null && cur != label262) {
                        AbstractInsnNode next = cur.getNext();
                        ltick.instructions.remove(cur);
                        cur = next;
                    }
                    // Insert lean hot path:
                    //   SlotContext slot13 = null;
                    //   ItemStack slot14 = stackHandler.getStackInSlot(i);
                    //   Optional slot15 = null;
                    //   if (functional && !slot14.isEmpty()) {
                    //       slot13 = oalgo$tickActiveStack(livingEntity, slot14, identifier, i, renderStates);
                    //   }
                    InsnList hot = new InsnList();
                    hot.add(new InsnNode(Opcodes.ACONST_NULL));
                    hot.add(new VarInsnNode(Opcodes.ASTORE, 13));
                    hot.add(new VarInsnNode(Opcodes.ALOAD, 7));
                    hot.add(new VarInsnNode(Opcodes.ILOAD, 10));
                    hot.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE,
                        "top/theillusivec4/curios/api/type/inventory/IDynamicStackHandler", "getStackInSlot",
                        "(I)Lnet/minecraft/world/item/ItemStack;", true));
                    hot.add(new VarInsnNode(Opcodes.ASTORE, 14));
                    hot.add(new InsnNode(Opcodes.ACONST_NULL));
                    hot.add(new VarInsnNode(Opcodes.ASTORE, 15));
                    hot.add(new VarInsnNode(Opcodes.ILOAD, 12));
                    hot.add(new JumpInsnNode(Opcodes.IFEQ, label262));
                    hot.add(new VarInsnNode(Opcodes.ALOAD, 14));
                    hot.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                        "net/minecraft/world/item/ItemStack", "isEmpty", "()Z", false));
                    hot.add(new JumpInsnNode(Opcodes.IFNE, label262));
                    hot.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    hot.add(new VarInsnNode(Opcodes.ALOAD, 14));
                    hot.add(new VarInsnNode(Opcodes.ALOAD, 6));
                    hot.add(new VarInsnNode(Opcodes.ILOAD, 10));
                    hot.add(new VarInsnNode(Opcodes.ALOAD, 9));
                    hot.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$tickActiveStack",
                        "(Lnet/minecraft/world/entity/LivingEntity;Lnet/minecraft/world/item/ItemStack;Ljava/lang/String;ILnet/minecraft/core/NonNullList;)Ltop/theillusivec4/curios/api/SlotContext;",
                        false));
                    hot.add(new VarInsnNode(Opcodes.ASTORE, 13));
                    ltick.instructions.insert(istore12, hot);

                    // Convert frame right after label262 to explicit F_FULL (locals 0..15)
                    AbstractInsnNode f262 = label262.getNext();
                    while (f262 != null && f262 instanceof LineNumberNode) f262 = f262.getNext();
                    if (f262 instanceof FrameNode fn) {
                        ltick.instructions.set(fn, new FrameNode(Opcodes.F_FULL, 16,
                            new Object[]{
                                "net/minecraft/world/entity/LivingEntity",
                                "top/theillusivec4/curios/api/type/capability/ICuriosItemHandler",
                                "java/util/Map",
                                "java/util/Iterator",
                                "java/util/Map$Entry",
                                "top/theillusivec4/curios/api/type/inventory/ICurioStacksHandler",
                                "java/lang/String",
                                "top/theillusivec4/curios/api/type/inventory/IDynamicStackHandler",
                                "top/theillusivec4/curios/api/type/inventory/IDynamicStackHandler",
                                "net/minecraft/core/NonNullList",
                                Opcodes.INTEGER,
                                "net/minecraft/core/NonNullList",
                                Opcodes.INTEGER,
                                "top/theillusivec4/curios/api/SlotContext",
                                "net/minecraft/world/item/ItemStack",
                                "java/util/Optional"
                            }, 0, new Object[]{}));
                    }

                    // Before matches1 (`aload 14; aload 16; invokestatic ItemStack.matches`): fast-skip both empty!
                    AbstractInsnNode m1LoadPrev = prevReal(matches1);
                    AbstractInsnNode m1LoadCurr = m1LoadPrev != null ? prevReal(m1LoadPrev) : null;
                    if (m1LoadCurr != null) {
                        InsnList skip1 = new InsnList();
                        skip1.add(new VarInsnNode(Opcodes.ALOAD, 14));
                        skip1.add(new VarInsnNode(Opcodes.ALOAD, 16));
                        skip1.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$bothEmpty",
                            "(Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/world/item/ItemStack;)Z", false));
                        skip1.add(new JumpInsnNode(Opcodes.IFNE, ji1.label));
                        ltick.instructions.insertBefore(m1LoadCurr, skip1);
                    }

                    // Right after ji1 (entering rare change branch): materialize slot13 & slot15
                    InsnList mat = new InsnList();
                    mat.add(new VarInsnNode(Opcodes.ALOAD, 13));
                    mat.add(new VarInsnNode(Opcodes.ALOAD, 6));
                    mat.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    mat.add(new VarInsnNode(Opcodes.ILOAD, 10));
                    mat.add(new VarInsnNode(Opcodes.ALOAD, 9));
                    mat.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$ensureSlotContext",
                        "(Ltop/theillusivec4/curios/api/SlotContext;Ljava/lang/String;Lnet/minecraft/world/entity/LivingEntity;ILnet/minecraft/core/NonNullList;)Ltop/theillusivec4/curios/api/SlotContext;",
                        false));
                    mat.add(new VarInsnNode(Opcodes.ASTORE, 13));
                    mat.add(new VarInsnNode(Opcodes.ALOAD, 14));
                    mat.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "top/theillusivec4/curios/api/CuriosApi",
                        "getCurio", "(Lnet/minecraft/world/item/ItemStack;)Ljava/util/Optional;", false));
                    mat.add(new VarInsnNode(Opcodes.ASTORE, 15));
                    ltick.instructions.insert(ji1, mat);

                    // Before matches2 (cosmetic slot): fast-skip both empty!
                    AbstractInsnNode m2LoadPrev = prevReal(matches2);
                    AbstractInsnNode m2LoadCurr = m2LoadPrev != null ? prevReal(m2LoadPrev) : null;
                    if (m2LoadCurr != null) {
                        InsnList skip2 = new InsnList();
                        skip2.add(new VarInsnNode(Opcodes.ALOAD, 17));
                        skip2.add(new VarInsnNode(Opcodes.ALOAD, 18));
                        skip2.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$bothEmpty",
                            "(Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/world/item/ItemStack;)Z", false));
                        skip2.add(new JumpInsnNode(Opcodes.IFNE, ji2.label));
                        ltick.instructions.insertBefore(m2LoadCurr, skip2);
                    }

                    // Strip LocalVariableNodes for 13/14/15 whose start label was deleted
                    if (ltick.localVariables != null) {
                        ltick.localVariables.removeIf(lv -> lv.index == 13 || lv.index == 14 || lv.index == 15);
                    }

                    addCuriosTickHelpers(cn);
                    any = true;
                }
            }
        }

        // 3. livingEquipmentChange + lambda$livingEquipmentChange$0
        MethodNode eqM = findMethod(cn, "livingEquipmentChange",
            "(Lnet/neoforged/neoforge/event/entity/living/LivingEquipmentChangeEvent;)V");
        if (eqM != null) {
            eqM.instructions.clear();
            if (eqM.localVariables != null) eqM.localVariables.clear();
            LabelNode lDone = new LabelNode();
            eqM.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            eqM.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                "net/neoforged/neoforge/event/entity/living/LivingEquipmentChangeEvent", "getEntity",
                "()Lnet/minecraft/world/entity/LivingEntity;", false));
            eqM.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "top/theillusivec4/curios/api/CuriosApi",
                "getCuriosInventoryOrNull",
                "(Lnet/minecraft/world/entity/LivingEntity;)Ltop/theillusivec4/curios/api/type/capability/ICuriosItemHandler;",
                false));
            eqM.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
            eqM.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            eqM.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lDone));
            eqM.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            eqM.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            eqM.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "lambda$livingEquipmentChange$0",
                "(Lnet/neoforged/neoforge/event/entity/living/LivingEquipmentChangeEvent;Ltop/theillusivec4/curios/api/type/capability/ICuriosItemHandler;)V",
                false));
            eqM.instructions.add(lDone);
            eqM.instructions.add(new FrameNode(Opcodes.F_FULL, 2,
                new Object[]{cn.name, "net/neoforged/neoforge/event/entity/living/LivingEquipmentChangeEvent"},
                0, new Object[]{}));
            eqM.instructions.add(new InsnNode(Opcodes.RETURN));
            eqM.maxStack = 2;
            eqM.maxLocals = 3;
            any = true;
        }

        MethodNode leq = findMethod(cn, "lambda$livingEquipmentChange$0",
            "(Lnet/neoforged/neoforge/event/entity/living/LivingEquipmentChangeEvent;Ltop/theillusivec4/curios/api/type/capability/ICuriosItemHandler;)V");
        if (leq != null) {
            boolean swapped = false;
            for (AbstractInsnNode n = leq.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKEINTERFACE
                    && "top/theillusivec4/curios/api/type/capability/ICuriosItemHandler".equals(mi.owner)
                    && "(Lcom/google/common/collect/Multimap;)V".equals(mi.desc)) {
                    if ("removeSlotModifiers".equals(mi.name)) {
                        leq.instructions.set(mi, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name,
                            "oalgo$removeSlotModsIfNonEmpty",
                            "(Ltop/theillusivec4/curios/api/type/capability/ICuriosItemHandler;Lcom/google/common/collect/Multimap;)V",
                            false));
                        swapped = true;
                    } else if ("addTransientSlotModifiers".equals(mi.name)) {
                        leq.instructions.set(mi, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name,
                            "oalgo$addSlotModsIfNonEmpty",
                            "(Ltop/theillusivec4/curios/api/type/capability/ICuriosItemHandler;Lcom/google/common/collect/Multimap;)V",
                            false));
                        swapped = true;
                    }
                }
            }
            if (swapped) {
                addSlotModGuardHelper(cn, "oalgo$removeSlotModsIfNonEmpty", "removeSlotModifiers");
                addSlotModGuardHelper(cn, "oalgo$addSlotModsIfNonEmpty", "addTransientSlotModifiers");
                any = true;
            }
        }

        // 4. onBreakBlock(BlockDropsEvent): early-return when droppedExperience <= 0 before new AtomicInteger
        MethodNode brk = findMethod(cn, "onBreakBlock", "(Lnet/neoforged/neoforge/event/level/BlockDropsEvent;)V");
        if (brk != null) {
            LabelNode lHasXp = new LabelNode();
            InsnList pre = new InsnList();
            pre.add(new VarInsnNode(Opcodes.ALOAD, 1));
            pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                "net/neoforged/neoforge/event/level/BlockDropsEvent", "getDroppedExperience", "()I", false));
            pre.add(new JumpInsnNode(Opcodes.IFGT, lHasXp));
            pre.add(new InsnNode(Opcodes.RETURN));
            pre.add(lHasXp);
            pre.add(new FrameNode(Opcodes.F_FULL, 2,
                new Object[]{cn.name, "net/neoforged/neoforge/event/level/BlockDropsEvent"}, 0, new Object[]{}));
            brk.instructions.insert(pre);
            any = true;
        }

        if (any) {
            st.notes.add("CuriosCommonEvents: zero-alloc tick/equipment/breakBlock hot paths (A4-J9a)");
        }
        return any;
    }

    private static void addSlotModGuardHelper(ClassNode cn, String helperName, String targetMethod) {
        String desc = "(Ltop/theillusivec4/curios/api/type/capability/ICuriosItemHandler;Lcom/google/common/collect/Multimap;)V";
        if (hasMethod(cn, helperName, desc)) return;
        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            helperName, desc, null, null);
        LabelNode lDone = new LabelNode();
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE,
            "com/google/common/collect/Multimap", "isEmpty", "()Z", true));
        h.instructions.add(new JumpInsnNode(Opcodes.IFNE, lDone));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE,
            "top/theillusivec4/curios/api/type/capability/ICuriosItemHandler", targetMethod,
            "(Lcom/google/common/collect/Multimap;)V", true));
        h.instructions.add(lDone);
        h.instructions.add(new FrameNode(Opcodes.F_FULL, 2,
            new Object[]{"top/theillusivec4/curios/api/type/capability/ICuriosItemHandler", "com/google/common/collect/Multimap"},
            0, new Object[]{}));
        h.instructions.add(new InsnNode(Opcodes.RETURN));
        h.maxStack = 2;
        h.maxLocals = 2;
        cn.methods.add(h);
    }

    private static void addCuriosTickHelpers(ClassNode cn) {
        // 1. oalgo$bothEmpty(ItemStack a, ItemStack b)Z
        String beDesc = "(Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/world/item/ItemStack;)Z";
        if (!hasMethod(cn, "oalgo$bothEmpty", beDesc)) {
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                "oalgo$bothEmpty", beDesc, null, null);
            LabelNode lFalse = new LabelNode();
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "isEmpty", "()Z", false));
            h.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lFalse));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "isEmpty", "()Z", false));
            h.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lFalse));
            h.instructions.add(new InsnNode(Opcodes.ICONST_1));
            h.instructions.add(new InsnNode(Opcodes.IRETURN));
            h.instructions.add(lFalse);
            h.instructions.add(new FrameNode(Opcodes.F_FULL, 2,
                new Object[]{"net/minecraft/world/item/ItemStack", "net/minecraft/world/item/ItemStack"}, 0, new Object[]{}));
            h.instructions.add(new InsnNode(Opcodes.ICONST_0));
            h.instructions.add(new InsnNode(Opcodes.IRETURN));
            h.maxStack = 1;
            h.maxLocals = 2;
            cn.methods.add(h);
        }

        // 2. oalgo$ensureSlotContext(SlotContext existing, String id, LivingEntity e, int idx, NonNullList renders)SlotContext
        String escDesc = "(Ltop/theillusivec4/curios/api/SlotContext;Ljava/lang/String;Lnet/minecraft/world/entity/LivingEntity;ILnet/minecraft/core/NonNullList;)Ltop/theillusivec4/curios/api/SlotContext;";
        if (!hasMethod(cn, "oalgo$ensureSlotContext", escDesc)) {
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                "oalgo$ensureSlotContext", escDesc, null, null);
            Object[] baseLocals = new Object[]{
                "top/theillusivec4/curios/api/SlotContext",
                "java/lang/String",
                "net/minecraft/world/entity/LivingEntity",
                Opcodes.INTEGER,
                "net/minecraft/core/NonNullList"
            };
            LabelNode lCreate = new LabelNode();
            LabelNode lRenderFalse = new LabelNode();
            LabelNode lNewCtx = new LabelNode();

            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lCreate));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new InsnNode(Opcodes.ARETURN));

            h.instructions.add(lCreate);
            h.instructions.add(new FrameNode(Opcodes.F_FULL, 5, baseLocals, 0, new Object[]{}));
            // boolean render = renders.size() > idx && ((Boolean) renders.get(idx)).booleanValue();
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/NonNullList", "size", "()I", false));
            h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3));
            h.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPLE, lRenderFalse));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
            h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/NonNullList", "get", "(I)Ljava/lang/Object;", false));
            h.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Boolean"));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Boolean", "booleanValue", "()Z", false));
            h.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lRenderFalse));
            h.instructions.add(new InsnNode(Opcodes.ICONST_1));
            h.instructions.add(new VarInsnNode(Opcodes.ISTORE, 5));
            h.instructions.add(new JumpInsnNode(Opcodes.GOTO, lNewCtx));

            h.instructions.add(lRenderFalse);
            h.instructions.add(new FrameNode(Opcodes.F_FULL, 5, baseLocals, 0, new Object[]{}));
            h.instructions.add(new InsnNode(Opcodes.ICONST_0));
            h.instructions.add(new VarInsnNode(Opcodes.ISTORE, 5));

            h.instructions.add(lNewCtx);
            h.instructions.add(new FrameNode(Opcodes.F_FULL, 6,
                new Object[]{
                    "top/theillusivec4/curios/api/SlotContext",
                    "java/lang/String",
                    "net/minecraft/world/entity/LivingEntity",
                    Opcodes.INTEGER,
                    "net/minecraft/core/NonNullList",
                    Opcodes.INTEGER
                }, 0, new Object[]{}));
            h.instructions.add(new TypeInsnNode(Opcodes.NEW, "top/theillusivec4/curios/api/SlotContext"));
            h.instructions.add(new InsnNode(Opcodes.DUP));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3));
            h.instructions.add(new InsnNode(Opcodes.ICONST_0));
            h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 5));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "top/theillusivec4/curios/api/SlotContext",
                "<init>", "(Ljava/lang/String;Lnet/minecraft/world/entity/LivingEntity;IZZ)V", false));
            h.instructions.add(new InsnNode(Opcodes.ARETURN));
            h.maxStack = 7;
            h.maxLocals = 6;
            cn.methods.add(h);
        }

        // 3. oalgo$tickActiveStack(LivingEntity e, ItemStack stack, String id, int idx, NonNullList renders)SlotContext
        String tasDesc = "(Lnet/minecraft/world/entity/LivingEntity;Lnet/minecraft/world/item/ItemStack;Ljava/lang/String;ILnet/minecraft/core/NonNullList;)Ltop/theillusivec4/curios/api/SlotContext;";
        if (!hasMethod(cn, "oalgo$tickActiveStack", tasDesc)) {
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                "oalgo$tickActiveStack", tasDesc, null, null);
            LabelNode lNoCurio = new LabelNode();
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/LivingEntity",
                "level", "()Lnet/minecraft/world/level/Level;", false));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack",
                "inventoryTick", "(Lnet/minecraft/world/level/Level;Lnet/minecraft/world/entity/Entity;Lnet/minecraft/world/entity/EquipmentSlot;)V",
                false));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "top/theillusivec4/curios/api/CuriosApi",
                "getCurioOrNull", "(Lnet/minecraft/world/item/ItemStack;)Ltop/theillusivec4/curios/api/type/capability/ICurio;",
                false));
            h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 5));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
            h.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lNoCurio));
            h.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$ensureSlotContext", escDesc, false));
            h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 6));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 6));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE,
                "top/theillusivec4/curios/api/type/capability/ICurio", "curioTick",
                "(Ltop/theillusivec4/curios/api/SlotContext;)V", true));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 6));
            h.instructions.add(new InsnNode(Opcodes.ARETURN));
            h.instructions.add(lNoCurio);
            h.instructions.add(new FrameNode(Opcodes.F_FULL, 6,
                new Object[]{
                    "net/minecraft/world/entity/LivingEntity",
                    "net/minecraft/world/item/ItemStack",
                    "java/lang/String",
                    Opcodes.INTEGER,
                    "net/minecraft/core/NonNullList",
                    "top/theillusivec4/curios/api/type/capability/ICurio"
                }, 0, new Object[]{}));
            h.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
            h.instructions.add(new InsnNode(Opcodes.ARETURN));
            h.maxStack = 5;
            h.maxLocals = 7;
            cn.methods.add(h);
        }
    }

    private static boolean patchCuriosApi(ClassNode cn, Stats st) {
        MethodNode mn = findMethod(cn, "isStackValid",
            "(Ltop/theillusivec4/curios/api/SlotContext;Lnet/minecraft/world/item/ItemStack;)Z");
        if (mn == null) return false;

        mn.instructions.clear();
        if (mn.localVariables != null) mn.localVariables.clear();

        LabelNode lNullEntity = new LabelNode();
        LabelNode lCheck = new LabelNode();
        InsnList il = mn.instructions;

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "top/theillusivec4/curios/api/SlotContext",
            "entity", "()Lnet/minecraft/world/entity/LivingEntity;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lNullEntity));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "top/theillusivec4/curios/api/CuriosSlotTypes",
            "getItemSlotTypes", "(Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/world/entity/LivingEntity;)Ljava/util/Map;",
            false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new JumpInsnNode(Opcodes.GOTO, lCheck));

        il.add(lNullEntity);
        il.add(new FrameNode(Opcodes.F_FULL, 3,
            new Object[]{"top/theillusivec4/curios/api/SlotContext", "net/minecraft/world/item/ItemStack",
                "net/minecraft/world/entity/LivingEntity"}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/neoforged/fml/loading/FMLLoader",
            "getCurrent", "()Lnet/neoforged/fml/loading/FMLLoader;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/fml/loading/FMLLoader",
            "getDist", "()Lnet/neoforged/api/distmarker/Dist;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/api/distmarker/Dist",
            "isClient", "()Z", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "top/theillusivec4/curios/api/CuriosSlotTypes",
            "getItemSlotTypes", "(Lnet/minecraft/world/item/ItemStack;Z)Ljava/util/Map;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));

        il.add(lCheck);
        il.add(new FrameNode(Opcodes.F_FULL, 4,
            new Object[]{"top/theillusivec4/curios/api/SlotContext", "net/minecraft/world/item/ItemStack",
                "net/minecraft/world/entity/LivingEntity", "java/util/Map"}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "top/theillusivec4/curios/api/SlotContext",
            "identifier", "()Ljava/lang/String;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "containsKey", "(Ljava/lang/Object;)Z", true));
        il.add(new InsnNode(Opcodes.IRETURN));
        mn.maxStack = 2;
        mn.maxLocals = 4;

        st.notes.add("CuriosApi.isStackValid: eliminate TreeMap + putAll allocation");
        return true;
    }

    private static boolean patchSurfaceFlatnessFilter(ClassNode cn, Stats st) {
        MethodNode mn = findMethod(cn, "shouldPlace",
            "(Lnet/minecraft/world/level/levelgen/placement/PlacementContext;Lnet/minecraft/util/RandomSource;Lnet/minecraft/core/BlockPos;)Z");
        if (mn == null) return false;

        mn.instructions.clear();
        if (mn.localVariables != null) mn.localVariables.clear();

        // locals: 0=this, 1=ctx, 2=rand, 3=origin, 4=level(WorldGenLevel),
        //         5=bx, 6=by, 7=bz, 8=mpos(MutableBlockPos), 9=count, 10=dx, 11=dz
        Object[] outerLocals = new Object[]{
            cn.name,
            "net/minecraft/world/level/levelgen/placement/PlacementContext",
            "net/minecraft/util/RandomSource",
            "net/minecraft/core/BlockPos",
            "net/minecraft/world/level/WorldGenLevel",
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            "net/minecraft/core/BlockPos$MutableBlockPos",
            Opcodes.INTEGER, Opcodes.INTEGER
        };
        Object[] innerLocals = new Object[]{
            cn.name,
            "net/minecraft/world/level/levelgen/placement/PlacementContext",
            "net/minecraft/util/RandomSource",
            "net/minecraft/core/BlockPos",
            "net/minecraft/world/level/WorldGenLevel",
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            "net/minecraft/core/BlockPos$MutableBlockPos",
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER
        };

        LabelNode lOuter = new LabelNode();
        LabelNode lInner = new LabelNode();
        LabelNode lNextDz = new LabelNode();
        LabelNode lNextDx = new LabelNode();
        LabelNode lFalse = new LabelNode();

        InsnList il = mn.instructions;
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
            "net/minecraft/world/level/levelgen/placement/PlacementContext", "level",
            "()Lnet/minecraft/world/level/WorldGenLevel;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getX", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getY", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getZ", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 7));
        il.add(new TypeInsnNode(Opcodes.NEW, "net/minecraft/core/BlockPos$MutableBlockPos"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "net/minecraft/core/BlockPos$MutableBlockPos", "<init>", "()V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 8));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 9));
        il.add(new IntInsnNode(Opcodes.BIPUSH, -2));
        il.add(new VarInsnNode(Opcodes.ISTORE, 10));

        il.add(lOuter);
        il.add(new FrameNode(Opcodes.F_FULL, outerLocals.length, outerLocals, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 10));
        il.add(new InsnNode(Opcodes.ICONST_2));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lFalse));
        il.add(new IntInsnNode(Opcodes.BIPUSH, -2));
        il.add(new VarInsnNode(Opcodes.ISTORE, 11));

        il.add(lInner);
        il.add(new FrameNode(Opcodes.F_FULL, innerLocals.length, innerLocals, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 11));
        il.add(new InsnNode(Opcodes.ICONST_2));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lNextDx));

        // mpos.set(bx + dx, by, bz + dz)
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new VarInsnNode(Opcodes.ILOAD, 10));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new VarInsnNode(Opcodes.ILOAD, 11));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos$MutableBlockPos",
            "set", "(III)Lnet/minecraft/core/BlockPos$MutableBlockPos;", false));
        il.add(new InsnNode(Opcodes.POP));
        // if (!level.getBlockState(mpos).isAir()) continue;
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/world/level/BlockGetter",
            "getBlockState", "(Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/state/BlockState;", true));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/state/BlockState",
            "isAir", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lNextDz));

        // mpos.set(bx + dx, by - 1, bz + dz)
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new VarInsnNode(Opcodes.ILOAD, 10));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.ISUB));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new VarInsnNode(Opcodes.ILOAD, 11));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos$MutableBlockPos",
            "set", "(III)Lnet/minecraft/core/BlockPos$MutableBlockPos;", false));
        il.add(new InsnNode(Opcodes.POP));
        // if (level.getBlockState(mpos).isFaceSturdy(level, mpos, Direction.UP)) { if (++count >= 6) return true; }
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/world/level/BlockGetter",
            "getBlockState", "(Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/state/BlockState;", true));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/core/Direction", "UP", "Lnet/minecraft/core/Direction;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/state/BlockState",
            "isFaceSturdy", "(Lnet/minecraft/world/level/BlockGetter;Lnet/minecraft/core/BlockPos;Lnet/minecraft/core/Direction;)Z",
            false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lNextDz));
        il.add(new IincInsnNode(9, 1));
        il.add(new VarInsnNode(Opcodes.ILOAD, 9));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 6));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPLT, lNextDz));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IRETURN));

        il.add(lNextDz);
        il.add(new FrameNode(Opcodes.F_FULL, innerLocals.length, innerLocals, 0, new Object[]{}));
        il.add(new IincInsnNode(11, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lInner));

        il.add(lNextDx);
        il.add(new FrameNode(Opcodes.F_FULL, outerLocals.length, outerLocals, 0, new Object[]{}));
        il.add(new IincInsnNode(10, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lOuter));

        il.add(lFalse);
        il.add(new FrameNode(Opcodes.F_FULL, outerLocals.length, outerLocals, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));

        mn.maxStack = 5;
        mn.maxLocals = 12;
        st.notes.add("SurfaceFlatnessFilter.shouldPlace: betweenClosedStream -> single MutableBlockPos short-circuit loop");
        return true;
    }

    private static boolean patchICurioBreakAnim(ClassNode cn, Stats st) {
        MethodNode mn = findMethod(cn, "playBreakAnimation",
            "(Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/world/entity/LivingEntity;)V");
        if (mn == null) return false;
        int replaced = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; ) {
            AbstractInsnNode next = n.getNext();
            if (n instanceof MethodInsnNode mi
                && mi.getOpcode() == Opcodes.INVOKESTATIC
                && "java/lang/Math".equals(mi.owner)
                && "random".equals(mi.name)
                && "()D".equals(mi.desc)) {
                InsnList rep = new InsnList();
                rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/concurrent/ThreadLocalRandom",
                    "current", "()Ljava/util/concurrent/ThreadLocalRandom;", false));
                rep.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/concurrent/ThreadLocalRandom",
                    "nextDouble", "()D", false));
                mn.instructions.insertBefore(mi, rep);
                mn.instructions.remove(mi);
                replaced++;
            }
            n = next;
        }
        if (replaced == 0) return false;
        st.notes.add("ICurio.playBreakAnimation: " + replaced + "x Math.random() -> ThreadLocalRandom.current().nextDouble()");
        return true;
    }

    // =========================================================================
    // 4. Puffish-Suite-26.4.jar
    // =========================================================================

    private static boolean patchVariablesImpl(ClassNode cn, Stats st) {
        MethodNode mn = findMethod(cn, "evaluate", "(Ljava/lang/Object;)Ljava/util/Map;");
        if (mn == null) return false;

        mn.instructions.clear();
        if (mn.localVariables != null) mn.localVariables.clear();

        // Map<String, R> res = HashMap.newHashMap(this.operations.size());
        // for (Map.Entry e : this.operations.entrySet()) {
        //     Object v = Objects.requireNonNull(((Function) e.getValue()).apply(t));
        //     res.put(e.getKey(), v);
        // }
        // return res;
        LabelNode lLoop = new LabelNode();
        LabelNode lDone = new LabelNode();
        Object[] loopLocals = new Object[]{cn.name, "java/lang/Object", "java/util/HashMap", "java/util/Iterator"};

        InsnList il = mn.instructions;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "operations", "Ljava/util/Map;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "size", "()I", true));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/HashMap", "newHashMap", "(I)Ljava/util/HashMap;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "operations", "Ljava/util/Map;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "entrySet", "()Ljava/util/Set;", true));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));

        il.add(lLoop);
        il.add(new FrameNode(Opcodes.F_FULL, loopLocals.length, loopLocals, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lDone));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/Map$Entry"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map$Entry", "getValue", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/function/Function"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/function/Function", "apply",
            "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Objects", "requireNonNull",
            "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map$Entry", "getKey", "()Ljava/lang/Object;", true));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/HashMap", "put",
            "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

        il.add(lDone);
        il.add(new FrameNode(Opcodes.F_FULL, loopLocals.length, loopLocals, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new InsnNode(Opcodes.ARETURN));
        mn.maxStack = 3;
        mn.maxLocals = 6;

        st.notes.add("VariablesImpl.evaluate: entrySet().stream().collect(toMap) -> direct HashMap loop");
        return true;
    }

    private static boolean patchCombineVariables(ClassNode cn, Stats st) {
        MethodNode mn = findMethod(cn, "evaluate", "(Ljava/lang/Object;)Ljava/util/Map;");
        if (mn == null) return false;

        mn.instructions.clear();
        if (mn.localVariables != null) mn.localVariables.clear();

        // locals: 0=this, 1=t, 2=res(HashMap), 3=list(List), 4=i, 5=n, 6=it(Iterator), 7=entry, 8=k, 9=v
        Object[] outerLocals = new Object[]{
            cn.name, "java/lang/Object", "java/util/HashMap", "java/util/List", Opcodes.INTEGER, Opcodes.INTEGER
        };
        Object[] innerLocals = new Object[]{
            cn.name, "java/lang/Object", "java/util/HashMap", "java/util/List", Opcodes.INTEGER, Opcodes.INTEGER,
            "java/util/Iterator"
        };

        LabelNode lOuter = new LabelNode();
        LabelNode lInner = new LabelNode();
        LabelNode lNextOuter = new LabelNode();
        LabelNode lDone = new LabelNode();

        InsnList il = mn.instructions;
        il.add(new TypeInsnNode(Opcodes.NEW, "java/util/HashMap"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/HashMap", "<init>", "()V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "variablesList", "Ljava/util/List;"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        il.add(new VarInsnNode(Opcodes.ISTORE, 5));

        il.add(lOuter);
        il.add(new FrameNode(Opcodes.F_FULL, outerLocals.length, outerLocals, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/puffish/skillsmod/api/calculation/Variables"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/puffish/skillsmod/api/calculation/Variables",
            "evaluate", "(Ljava/lang/Object;)Ljava/util/Map;", true));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "entrySet", "()Ljava/util/Set;", true));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));

        il.add(lInner);
        il.add(new FrameNode(Opcodes.F_FULL, innerLocals.length, innerLocals, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lNextOuter));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/Map$Entry"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map$Entry", "getKey", "()Ljava/lang/Object;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 8));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map$Entry", "getValue", "()Ljava/lang/Object;", true));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Objects", "requireNonNull",
            "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 9));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/HashMap", "put",
            "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lInner));
        // Duplicate key -> throw IllegalStateException (matches Collectors.toMap)
        il.add(new TypeInsnNode(Opcodes.NEW, "java/lang/IllegalStateException"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/String", "valueOf",
            "(Ljava/lang/Object;)Ljava/lang/String;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/IllegalStateException", "<init>",
            "(Ljava/lang/String;)V", false));
        il.add(new InsnNode(Opcodes.ATHROW));

        il.add(lNextOuter);
        il.add(new FrameNode(Opcodes.F_FULL, outerLocals.length, outerLocals, 0, new Object[]{}));
        il.add(new IincInsnNode(4, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lOuter));

        il.add(lDone);
        il.add(new FrameNode(Opcodes.F_FULL, outerLocals.length, outerLocals, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new InsnNode(Opcodes.ARETURN));
        mn.maxStack = 3;
        mn.maxLocals = 10;

        st.notes.add("VariablesImpl$CombineVariables.evaluate: stream/flatMap/toMap -> direct loop");
        return true;
    }

    private static boolean patchDamageTypeCondition(ClassNode cn, Stats st) {
        MethodNode mn = findMethod(cn, "apply", "(Lnet/minecraft/world/damagesource/DamageType;)Ljava/util/Optional;");
        if (mn == null) return false;

        mn.instructions.clear();
        if (mn.localVariables != null) mn.localVariables.clear();

        // HolderSet hs = this.damageTypeEntries;
        // for (int i = 0, n = hs.size(); i < n; i++) {
        //     if (hs.get(i).value() == damageType) return Optional.of(Boolean.TRUE);
        // }
        // return Optional.of(Boolean.FALSE);
        Object[] loopLocals = new Object[]{
            cn.name, "net/minecraft/world/damagesource/DamageType", "net/minecraft/core/HolderSet",
            Opcodes.INTEGER, Opcodes.INTEGER
        };
        LabelNode lLoop = new LabelNode();
        LabelNode lNext = new LabelNode();
        LabelNode lDone = new LabelNode();

        InsnList il = mn.instructions;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "damageTypeEntries", "Lnet/minecraft/core/HolderSet;"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/core/HolderSet", "size", "()I", true));
        il.add(new VarInsnNode(Opcodes.ISTORE, 4));

        il.add(lLoop);
        il.add(new FrameNode(Opcodes.F_FULL, loopLocals.length, loopLocals, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/core/HolderSet",
            "get", "(I)Lnet/minecraft/core/Holder;", true));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/core/Holder",
            "value", "()Ljava/lang/Object;", true));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lNext));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "java/lang/Boolean", "TRUE", "Ljava/lang/Boolean;"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Optional", "of",
            "(Ljava/lang/Object;)Ljava/util/Optional;", false));
        il.add(new InsnNode(Opcodes.ARETURN));

        il.add(lNext);
        il.add(new FrameNode(Opcodes.F_FULL, loopLocals.length, loopLocals, 0, new Object[]{}));
        il.add(new IincInsnNode(3, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

        il.add(lDone);
        il.add(new FrameNode(Opcodes.F_FULL, loopLocals.length, loopLocals, 0, new Object[]{}));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "java/lang/Boolean", "FALSE", "Ljava/lang/Boolean;"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Optional", "of",
            "(Ljava/lang/Object;)Ljava/util/Optional;", false));
        il.add(new InsnNode(Opcodes.ARETURN));
        mn.maxStack = 2;
        mn.maxLocals = 5;

        st.notes.add("DamageTypeCondition.apply: HolderSet.stream().anyMatch() -> indexed loop");
        return true;
    }

    // =========================================================================
    // 5. Placebo-Suite-26.4.jar
    // =========================================================================

    private static boolean patchRecipeMapMixin(ClassNode cn, Stats st) {
        MethodNode initM = findMethod(cn, "<init>", "()V");
        MethodNode getM = findMethod(cn, "getCachedList",
            "(Lnet/minecraft/world/item/crafting/RecipeType;)Ldev/shadowsoffire/fastsuite/CachedRecipeList;");
        if (initM == null || getM == null) return false;

        // 1. Replace `new HashMap(); Collections.synchronizedMap(...)` -> `new ConcurrentHashMap()` in <init>
        boolean swappedMap = false;
        for (AbstractInsnNode n = initM.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                && mi.getOpcode() == Opcodes.INVOKESTATIC
                && "java/util/Collections".equals(mi.owner)
                && "synchronizedMap".equals(mi.name)) {
                AbstractInsnNode invInit = prevReal(mi);
                AbstractInsnNode dup = invInit != null ? prevReal(invInit) : null;
                AbstractInsnNode nw = dup != null ? prevReal(dup) : null;
                if (nw instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && "java/util/HashMap".equals(ti.desc)
                    && invInit instanceof MethodInsnNode im && im.getOpcode() == Opcodes.INVOKESPECIAL && "java/util/HashMap".equals(im.owner)) {
                    ti.desc = "java/util/concurrent/ConcurrentHashMap";
                    im.owner = "java/util/concurrent/ConcurrentHashMap";
                    initM.instructions.remove(mi);
                    swappedMap = true;
                    break;
                }
            }
        }
        if (!swappedMap) return false;

        // 2. Insert lock-free fast-path before monitorenter in getCachedList
        LabelNode lSlow = new LabelNode();
        InsnList fast = new InsnList();
        fast.add(new VarInsnNode(Opcodes.ALOAD, 1));
        fast.add(new JumpInsnNode(Opcodes.IFNULL, lSlow));
        fast.add(new VarInsnNode(Opcodes.ALOAD, 0));
        fast.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "fastsuite$cache", "Ljava/util/Map;"));
        fast.add(new VarInsnNode(Opcodes.ALOAD, 1));
        fast.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get",
            "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        fast.add(new TypeInsnNode(Opcodes.CHECKCAST, "dev/shadowsoffire/fastsuite/CachedRecipeList"));
        fast.add(new VarInsnNode(Opcodes.ASTORE, 3));
        fast.add(new VarInsnNode(Opcodes.ALOAD, 3));
        fast.add(new JumpInsnNode(Opcodes.IFNULL, lSlow));
        fast.add(new VarInsnNode(Opcodes.ALOAD, 3));
        fast.add(new InsnNode(Opcodes.ARETURN));
        fast.add(lSlow);
        fast.add(new FrameNode(Opcodes.F_FULL, 2,
            new Object[]{cn.name, "net/minecraft/world/item/crafting/RecipeType"}, 0, new Object[]{}));
        getM.instructions.insert(fast);

        st.notes.add("RecipeMapMixin: ConcurrentHashMap + lock-free getCachedList() fast-path");
        return true;
    }

    private static boolean patchCachedRecipeList(ClassNode cn, Stats st) {
        MethodNode clinit = findMethod(cn, "<clinit>", "()V");
        MethodNode initM = findMethod(cn, "<init>",
            "(Lnet/minecraft/world/item/crafting/RecipeType;Ljava/util/Collection;)V");
        MethodNode getRec = findMethod(cn, "getRecipesFor",
            "(Lnet/minecraft/world/item/crafting/RecipeInput;Lnet/minecraft/world/level/Level;)Ljava/util/stream/Stream;");
        if (initM == null || getRec == null) return false;

        // 1. Replace Collections.synchronizedMap(new IdentityHashMap<>()) -> new ConcurrentHashMap<>() in <clinit>
        int swappedCaches = 0;
        if (clinit != null) {
            for (AbstractInsnNode n = clinit.instructions.getFirst(); n != null; ) {
                AbstractInsnNode next = n.getNext();
                if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && "java/util/Collections".equals(mi.owner)
                    && "synchronizedMap".equals(mi.name)) {
                    AbstractInsnNode invInit = prevReal(mi);
                    AbstractInsnNode dup = invInit != null ? prevReal(invInit) : null;
                    AbstractInsnNode nw = dup != null ? prevReal(dup) : null;
                    if (nw instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && "java/util/IdentityHashMap".equals(ti.desc)
                        && invInit instanceof MethodInsnNode im && im.getOpcode() == Opcodes.INVOKESPECIAL && "java/util/IdentityHashMap".equals(im.owner)) {
                        ti.desc = "java/util/concurrent/ConcurrentHashMap";
                        im.owner = "java/util/concurrent/ConcurrentHashMap";
                        clinit.instructions.remove(mi);
                        swappedCaches++;
                    }
                }
                n = next;
            }
        }

        // 2. Add private final Comparator oalgo$priorityCmp initialized in <init> right after putfield effectivePriorities
        if (!hasField(cn, "oalgo$priorityCmp")) {
            cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
                "oalgo$priorityCmp", "Ljava/util/Comparator;", null, null));
        }
        boolean initCmp = false;
        for (AbstractInsnNode n = initM.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi
                && fi.getOpcode() == Opcodes.PUTFIELD
                && cn.name.equals(fi.owner)
                && "effectivePriorities".equals(fi.name)) {
                InsnList initC = new InsnList();
                initC.add(new VarInsnNode(Opcodes.ALOAD, 0));
                initC.add(new VarInsnNode(Opcodes.ALOAD, 0));
                initC.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "effectivePriorities",
                    "Lit/unimi/dsi/fastutil/objects/Object2IntMap;"));
                initC.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Comparator", "comparingInt",
                    "(Ljava/util/function/ToIntFunction;)Ljava/util/Comparator;", true));
                initC.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "oalgo$priorityCmp", "Ljava/util/Comparator;"));
                initM.instructions.insert(fi, initC);
                initCmp = true;
                break;
            }
        }
        if (!initCmp) return false;

        // 3. Optimize getRecipesFor(inv, level): preserve tail from `aload_0; aload_3; aload_0; getfield alwaysCheck; invokevirtual mergeByPriority`
        AbstractInsnNode sortCall = null;
        for (AbstractInsnNode n = getRec.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                && "java/util/List".equals(mi.owner)
                && "sort".equals(mi.name)) {
                sortCall = mi;
                break;
            }
        }
        if (sortCall == null) return false;

        // Delete everything from first instruction up to and including sortCall
        AbstractInsnNode tailStart = sortCall.getNext();
        AbstractInsnNode cur = getRec.instructions.getFirst();
        while (cur != null && cur != tailStart) {
            AbstractInsnNode next = cur.getNext();
            getRec.instructions.remove(cur);
            cur = next;
        }
        if (getRec.localVariables != null) {
            getRec.localVariables.removeIf(lv -> lv.index == 3);
        }

        // Insert optimized prefix:
        //   ObjectOpenHashSet gathered = this.gatherCandidates(inv);
        //   List candidates;
        //   if (gathered.isEmpty()) {
        //       if (this.alwaysCheck.isEmpty()) return Stream.empty();
        //       candidates = Collections.emptyList();
        //   } else {
        //       candidates = new ArrayList(gathered);
        //       if (candidates.size() > 1) candidates.sort(this.oalgo$priorityCmp);
        //   }
        LabelNode lNotEmpty = new LabelNode();
        LabelNode lMerge = new LabelNode();
        InsnList pre = new InsnList();
        pre.add(new VarInsnNode(Opcodes.ALOAD, 0));
        pre.add(new VarInsnNode(Opcodes.ALOAD, 1));
        pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "gatherCandidates",
            "(Lnet/minecraft/world/item/crafting/RecipeInput;)Lit/unimi/dsi/fastutil/objects/ObjectOpenHashSet;",
            false));
        pre.add(new VarInsnNode(Opcodes.ASTORE, 4));
        pre.add(new VarInsnNode(Opcodes.ALOAD, 4));
        pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
            "it/unimi/dsi/fastutil/objects/ObjectOpenHashSet", "isEmpty", "()Z", false));
        pre.add(new JumpInsnNode(Opcodes.IFEQ, lNotEmpty));
        pre.add(new VarInsnNode(Opcodes.ALOAD, 0));
        pre.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "alwaysCheck", "Ljava/util/List;"));
        pre.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
        LabelNode lUseEmptyList = new LabelNode();
        pre.add(new JumpInsnNode(Opcodes.IFEQ, lUseEmptyList));
        pre.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/stream/Stream", "empty",
            "()Ljava/util/stream/Stream;", true));
        pre.add(new InsnNode(Opcodes.ARETURN));
        pre.add(lUseEmptyList);
        pre.add(new FrameNode(Opcodes.F_FULL, 5,
            new Object[]{cn.name, "net/minecraft/world/item/crafting/RecipeInput", "net/minecraft/world/level/Level",
                Opcodes.TOP, "it/unimi/dsi/fastutil/objects/ObjectOpenHashSet"}, 0, new Object[]{}));
        pre.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Collections", "emptyList", "()Ljava/util/List;", false));
        pre.add(new VarInsnNode(Opcodes.ASTORE, 3));
        pre.add(new JumpInsnNode(Opcodes.GOTO, lMerge));

        pre.add(lNotEmpty);
        pre.add(new FrameNode(Opcodes.F_FULL, 5,
            new Object[]{cn.name, "net/minecraft/world/item/crafting/RecipeInput", "net/minecraft/world/level/Level",
                Opcodes.TOP, "it/unimi/dsi/fastutil/objects/ObjectOpenHashSet"}, 0, new Object[]{}));
        pre.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        pre.add(new InsnNode(Opcodes.DUP));
        pre.add(new VarInsnNode(Opcodes.ALOAD, 4));
        pre.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "(Ljava/util/Collection;)V", false));
        pre.add(new VarInsnNode(Opcodes.ASTORE, 3));
        pre.add(new VarInsnNode(Opcodes.ALOAD, 3));
        pre.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        pre.add(new InsnNode(Opcodes.ICONST_1));
        pre.add(new JumpInsnNode(Opcodes.IF_ICMPLE, lMerge));
        pre.add(new VarInsnNode(Opcodes.ALOAD, 3));
        pre.add(new VarInsnNode(Opcodes.ALOAD, 0));
        pre.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "oalgo$priorityCmp", "Ljava/util/Comparator;"));
        pre.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "sort", "(Ljava/util/Comparator;)V", true));

        pre.add(lMerge);
        pre.add(new FrameNode(Opcodes.F_FULL, 4,
            new Object[]{cn.name, "net/minecraft/world/item/crafting/RecipeInput", "net/minecraft/world/level/Level",
                "java/util/List"}, 0, new Object[]{}));
        getRec.instructions.insertBefore(tailStart, pre);

        st.notes.add("CachedRecipeList: " + swappedCaches + "x ConcurrentHashMap caches + cached Comparator + empty/singleton fast-paths");
        return true;
    }
}
"""


def resolve_jars(inputs: list[Path]) -> list[Path]:
    resolved: list[Path] = []
    for p in inputs:
        if p.is_dir():
            for name in TARGET_JARS:
                cand = p / name
                if cand.is_file():
                    resolved.append(cand)
        elif p.is_file():
            resolved.append(p)
        else:
            raise FileNotFoundError(f"Path not found: {p}")
    return resolved


def run_patcher(mode: str, jars: list[Path], asm_dir: str | None = None) -> int:
    javac, java = find_java_tools()
    asm_cp = find_asm_classpath(asm_dir)
    with tempfile.TemporaryDirectory(prefix="oalgo_s50_jar9_") as tmpdir:
        src = Path(tmpdir) / "S50Jar9Patcher.java"
        src.write_text(JAVA_PATCHER, encoding="utf-8", newline="\n")
        cp_sep = ";" if sys.platform == "win32" else ":"
        comp = subprocess.run(
            [javac, "--release", "21", "-cp", asm_cp, str(src)],
            cwd=tmpdir,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        if comp.returncode != 0:
            sys.stderr.write(comp.stdout)
            return 2

        cmd = [java, "-cp", f"{tmpdir}{cp_sep}{asm_cp}", "S50Jar9Patcher", mode, *[str(j) for j in jars]]
        run = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")
        sys.stdout.write(run.stdout)
        if run.returncode == 0 and mode == "apply":
            for j in jars:
                verify_zip_integrity(j)
        return run.returncode


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="OalgoCraft S50 JAR-9 Spellcasting & Curios bytecode patcher")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--check", action="store_true", help="Exit 0 if up-to-date, 1 if pending, 2 on error")
    group.add_argument("--apply", action="store_true", help="Apply patches idempotently")
    parser.add_argument("--asm-dir", default=None, help="Optional folder containing OW2 ASM 9 jars")
    parser.add_argument("inputs", nargs="+", type=Path, help="Target JAR file(s) or mods directory")
    args = parser.parse_args(argv)

    try:
        jars = resolve_jars(args.inputs)
    except FileNotFoundError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    if not jars:
        print("ERROR: No target S50 JAR-9 JARs found.", file=sys.stderr)
        return 2

    mode = "apply" if args.apply else "check"
    return run_patcher(mode, jars, asm_dir=args.asm_dir)


if __name__ == "__main__":
    raise SystemExit(main())
