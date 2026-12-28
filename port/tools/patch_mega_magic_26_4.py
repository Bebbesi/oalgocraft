#!/usr/bin/env python3
"""OalgoCraft Mega-Swarm Slice 3 — Magic, RPG, Tinkers & Progression JARs Patcher.

Deterministic, idempotent OW2 ASM 9.11 bytecode bug-fixer & Java 25 optimizer
covering ALL 15 exclusive Slice 3 JARs (MC 26.4, NeoForge 26.4.0.32-beta, JDK 25):

  1. ArsNouveau-Suite-26.4.jar
  2. IronsSpellbooks-Suite-26.4.jar
  3. Malum-Suite-26.4.jar
  4. Occultism-Suite-26.4.jar
  5. ForbiddenArcanus-Suite-26.4.jar
  6. NaturesAura-Suite-26.4.jar
  7. goety-3.2.3.jar
  8. hexerei-26.4.jar
  9. eidolon_repraised-26.4.jar
 10. Tinkers-Suite-26.4.jar
 11. macabre-26.4.jar
 12. Puffish-Suite-26.4.jar
 13. Curios-Suite-26.4.jar
 14. Darkhax-Suite-26.4.jar
 15. Placebo-Suite-26.4.jar

Safety invariants:
- Strictly uses ClassWriter(cr, ClassWriter.COMPUTE_MAXS) on existing methods:
  never recomputes StackMapTables of existing methods.
- Every newly emitted helper method has exact explicit StackMapTable frames.
- Every modified class passes CheckClassAdapter + BasicVerifier before acceptance.
- Preserves ZIP_STORED for META-INF/jarjar/*.jar & directories; strips signatures.
- Delegates base Java 25 lazy-helper pass (Enum.values, constant Pattern.compile,
  Math.random -> ThreadLocalRandom, local StringBuffer -> StringBuilder) to
  j25_opt_core.py.
- Also replaces conservative non-escaping zero-arg `new java.util.Random()` calls
  in non-<init>/<clinit> methods with `ThreadLocalRandom.current()`.

Usage:
  python port/tools/patch_mega_magic_26_4.py --check <mods_dir_or_jar>... [--asm-dir <dir>]
  python port/tools/patch_mega_magic_26_4.py --apply <mods_dir_or_jar>... [--asm-dir <dir>]
Exit codes: 0 ok/applied, 1 pending changes (--check), 2 error.
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import j25_opt_core
from jar_tools import (
    find_asm_classpath,
    find_java_tools,
    verify_zip_integrity,
)

TARGET_JARS = (
    "ArsNouveau-Suite-26.4.jar",
    "IronsSpellbooks-Suite-26.4.jar",
    "Malum-Suite-26.4.jar",
    "Occultism-Suite-26.4.jar",
    "ForbiddenArcanus-Suite-26.4.jar",
    "NaturesAura-Suite-26.4.jar",
    "goety-3.2.3.jar",
    "hexerei-26.4.jar",
    "eidolon_repraised-26.4.jar",
    "Tinkers-Suite-26.4.jar",
    "macabre-26.4.jar",
    "Puffish-Suite-26.4.jar",
    "Curios-Suite-26.4.jar",
    "Darkhax-Suite-26.4.jar",
    "Placebo-Suite-26.4.jar",
)

JAVA_PATCHER = r"""
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

import java.io.*;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;

public final class MegaMagicPatcher {
    static final class Stats {
        int classesPatched;
        int newRandomReplaced;
        int verifierRejected;
        List<String> notes = new ArrayList<>();
    }

    public static void main(String[] args) throws Exception {
        if (args.length < 2) {
            System.err.println("Usage: MegaMagicPatcher <check|apply> <jar1> [jar2 ...]");
            System.exit(2);
        }
        boolean apply = "apply".equals(args[0]);
        if (!apply && !"check".equals(args[0])) {
            System.err.println("Invalid mode: " + args[0]);
            System.exit(2);
        }
        boolean anyPending = false;
        for (int i = 1; i < args.length; i++) {
            Path jar = Path.of(args[i]);
            if (!Files.isRegularFile(jar)) {
                System.err.println("MISSING_JAR: " + jar);
                System.exit(2);
            }
            Stats st = new Stats();
            boolean changed = processJar(jar, apply, st);
            if (changed) anyPending = true;
            System.out.printf("MEGA_MAGIC JAR=%s mode=%s changed=%s patched=%d newRand=%d rejected=%d%n",
                jar.getFileName(), args[0], changed, st.classesPatched, st.newRandomReplaced, st.verifierRejected);
            for (String note : st.notes) {
                System.out.println("  + " + note);
            }
        }
        if (!apply && anyPending) {
            System.exit(1);
        }
    }

    private static boolean processJar(Path jarPath, boolean apply, Stats st) throws Exception {
        String jname = jarPath.getFileName().toString();
        byte[] orig = Files.readAllBytes(jarPath);
        List<ZipEntry> entries = new ArrayList<>();
        Map<String, byte[]> entryData = new LinkedHashMap<>();

        try (ZipInputStream zis = new ZipInputStream(new ByteArrayInputStream(orig))) {
            ZipEntry ze;
            while ((ze = zis.getNextEntry()) != null) {
                String name = ze.getName();
                if (entryData.containsKey(name)) continue;
                entries.add(ze);
                entryData.put(name, zis.readAllBytes());
            }
        }

        boolean anyChanged = false;
        Map<String, byte[]> replacements = new HashMap<>();

        for (ZipEntry ze : entries) {
            String name = ze.getName();
            if (!name.endsWith(".class") || name.equals("module-info.class") || name.startsWith("META-INF/versions/")) {
                continue;
            }
            byte[] data = entryData.get(name);
            byte[] out = transformClass(jname, name.substring(0, name.length() - 6), data, st);
            if (out != null) {
                anyChanged = true;
                st.classesPatched++;
                if (apply) replacements.put(name, out);
            }
        }

        if (!anyChanged) return false;
        if (!apply) return true;

        ByteArrayOutputStream baos = new ByteArrayOutputStream(orig.length + 65536);
        try (ZipOutputStream zos = new ZipOutputStream(baos)) {
            zos.setLevel(6);
            for (ZipEntry e : entries) {
                String name = e.getName();
                if (isSig(name)) continue;
                byte[] data = replacements.getOrDefault(name, entryData.get(name));
                ZipEntry oe = new ZipEntry(name);
                if (e.getLastModifiedTime() != null) oe.setLastModifiedTime(e.getLastModifiedTime());
                int m = (e.isDirectory() || e.getMethod() == ZipEntry.STORED || name.startsWith("META-INF/jarjar/"))
                    ? ZipEntry.STORED : ZipEntry.DEFLATED;
                oe.setMethod(m);
                if (m == ZipEntry.STORED) {
                    oe.setSize(data.length);
                    oe.setCompressedSize(data.length);
                    CRC32 crc = new CRC32();
                    crc.update(data);
                    oe.setCrc(crc.getValue());
                }
                zos.putNextEntry(oe);
                if (!e.isDirectory()) zos.write(data);
                zos.closeEntry();
            }
        }

        Path tmp = jarPath.resolveSibling(jarPath.getFileName().toString() + ".mmtmp");
        Files.write(tmp, baos.toByteArray());
        try (ZipFile zf = new ZipFile(tmp.toFile())) {
            Enumeration<? extends ZipEntry> en = zf.entries();
            while (en.hasMoreElements()) {
                ZipEntry zze = en.nextElement();
                try (InputStream is = zf.getInputStream(zze)) {
                    is.readAllBytes();
                }
            }
        }
        IOException last = null;
        for (int attempt = 0; attempt < 8; attempt++) {
            try {
                Files.move(tmp, jarPath, StandardCopyOption.REPLACE_EXISTING);
                last = null;
                break;
            } catch (IOException ex) {
                last = ex;
                Thread.sleep(400);
            }
        }
        if (last != null) {
            Files.deleteIfExists(tmp);
            throw last;
        }
        return true;
    }

    private static boolean isSig(String name) {
        if (!name.startsWith("META-INF/")) return false;
        String u = name.toUpperCase(Locale.ROOT);
        return u.endsWith(".SF") || u.endsWith(".RSA") || u.endsWith(".DSA") || u.endsWith(".EC");
    }

    private static boolean isMixin(ClassNode cn) {
        if (cn.invisibleAnnotations != null) {
            for (AnnotationNode an : cn.invisibleAnnotations)
                if ("Lorg/spongepowered/asm/mixin/Mixin;".equals(an.desc)) return true;
        }
        if (cn.visibleAnnotations != null) {
            for (AnnotationNode an : cn.visibleAnnotations)
                if ("Lorg/spongepowered/asm/mixin/Mixin;".equals(an.desc)) return true;
        }
        return false;
    }

    private static AbstractInsnNode prevReal(AbstractInsnNode n) {
        n = n == null ? null : n.getPrevious();
        while (n != null && n.getOpcode() == -1) n = n.getPrevious();
        return n;
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        n = n == null ? null : n.getNext();
        while (n != null && n.getOpcode() == -1) n = n.getNext();
        return n;
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) return mn;
        }
        return null;
    }

    private static boolean hasMethod(ClassNode cn, String name) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name)) return true;
        }
        return false;
    }

    private static boolean hasField(ClassNode cn, String name) {
        for (FieldNode fn : cn.fields) {
            if (fn.name.equals(name)) return true;
        }
        return false;
    }

    private static byte[] transformClass(String jarName, String clsName, byte[] data, Stats st) {
        ClassReader cr;
        try {
            cr = new ClassReader(data);
        } catch (Throwable t) {
            return null;
        }
        ClassNode cn = new ClassNode(Opcodes.ASM9);
        try {
            cr.accept(cn, 0);
        } catch (Throwable t) {
            return null;
        }
        if ((cn.access & (Opcodes.ACC_INTERFACE | Opcodes.ACC_ANNOTATION | Opcodes.ACC_MODULE)) != 0) return null;
        if ((cn.version & 0xFFFF) > 69) return null;
        if (isMixin(cn)) return null;

        boolean mod = false;
        boolean emitFrames = (cn.version & 0xFFFF) >= Opcodes.V1_6;

        // Specific targeted transforms per JAR / class
        if ("ArsNouveau-Suite-26.4.jar".equals(jarName)) {
            switch (clsName) {
                case "com/hollingsworth/arsnouveau/common/entity/pathfinding/MinecoloniesAdvancedPathNavigate":
                    mod |= patchSafeAttrGetValue(cn, "moveToXYZ", "(DDDD)Lcom/hollingsworth/arsnouveau/common/entity/pathfinding/PathResult;", 16.0, emitFrames, st);
                    mod |= patchSafeAttrGetValue(cn, "moveAwayFromXYZ", "(Lnet/minecraft/core/BlockPos;DDZ)Lcom/hollingsworth/arsnouveau/common/entity/pathfinding/PathResult;", 16.0, emitFrames, st);
                    break;
                case "com/hollingsworth/arsnouveau/common/block/tile/VolcanicSourcelinkTile":
                    mod |= guardBetweenClosedLoaded(cn, "getTagInArea", "(Lnet/minecraft/tags/TagKey;I)Lnet/minecraft/core/BlockPos;", "net/minecraft/world/level/Level", "getBlockState", emitFrames, st);
                    mod |= guardBetweenClosedLoaded(cn, "getBlockInArea", "(Lnet/minecraft/world/level/block/Block;I)Lnet/minecraft/core/BlockPos;", "net/minecraft/world/level/Level", "getBlockState", emitFrames, st);
                    break;
                case "com/hollingsworth/arsnouveau/common/block/tile/WhirlisprigTile":
                    mod |= guardBetweenClosedLoaded(cn, "evaluateGrove", "()V", "net/minecraft/world/level/Level", "getBlockState", emitFrames, st);
                    break;
                case "com/hollingsworth/arsnouveau/common/entity/AmethystGolem":
                    mod |= guardBetweenClosedLoaded(cn, "scanBlocks", "()V", "net/minecraft/world/level/Level", "getBlockState", emitFrames, st);
                    break;
                case "com/hollingsworth/arsnouveau/common/entity/statemachine/starbuncle/HarvestBerryState":
                    mod |= guardBetweenClosedLoaded(cn, "getNearbyManaBerry", "(Lnet/minecraft/world/level/Level;Lcom/hollingsworth/arsnouveau/common/entity/Starbuncle;)Lnet/minecraft/core/BlockPos;", "net/minecraft/world/level/Level", "getBlockState", emitFrames, st);
                    break;
                case "com/hollingsworth/arsnouveau/common/spell/effect/EffectColdSnap":
                    mod |= guardBetweenClosedLoaded(cn, "replaceableBetween", "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;Lnet/minecraft/core/BlockPos;)Ljava/util/Set;", "net/minecraft/world/level/Level", "getBlockState", emitFrames, st);
                    break;
                case "com/hollingsworth/arsnouveau/api/util/NearbyPlayerCache":
                    mod |= patchNearbyPlayerCache(cn, emitFrames, st);
                    break;
                case "com/hollingsworth/arsnouveau/common/crafting/recipes/DispelEntityRecipe":
                    mod |= patchDispelEntityRecipe(cn, emitFrames, st);
                    break;
                case "com/mystchonky/arsocultas/content/spirit_jar/SpiritJarBehaviour":
                    mod |= patchSpiritJarBehaviour(cn, emitFrames, st);
                    break;
                case "com/hollingsworth/arsnouveau/common/mob_jar/PiglinBehavior":
                    mod |= patchPiglinBehavior(cn, emitFrames, st);
                    break;
                case "com/hollingsworth/arsnouveau/common/ritual/RitualHealing":
                    mod |= patchRitualHealing(cn, emitFrames, st);
                    break;
                case "com/hollingsworth/arsnouveau/common/ritual/RitualScrying":
                    mod |= patchRitualScrying(cn, emitFrames, st);
                    break;
            }
        } else if ("IronsSpellbooks-Suite-26.4.jar".equals(jarName)) {
            switch (clsName) {
                case "io/redspace/ironsspellbooks/entity/spells/ender_chain/EnderChain":
                    mod |= patchEnderChain(cn, st);
                    break;
                case "io/redspace/ironsspellbooks/api/util/Utils":
                    mod |= guardBetweenClosedLoaded(cn, "doMobBreakSuffocatingBlocks", "(Lnet/minecraft/world/entity/LivingEntity;Lnet/minecraft/world/phys/Vec3;)V", "net/minecraft/world/level/Level", "getBlockState", emitFrames, st);
                    break;
                case "io/redspace/ironsspellbooks/capabilities/magic/PlayerCooldowns":
                    mod |= patchPlayerCooldowns(cn, emitFrames, st);
                    break;
                case "io/redspace/ironsspellbooks/capabilities/magic/PlayerRecasts":
                    mod |= patchPlayerRecasts(cn, emitFrames, st);
                    break;
                case "io/redspace/ironsspellbooks/capabilities/magic/PortalManager":
                    mod |= patchPortalManager(cn, emitFrames, st);
                    break;
                case "io/redspace/ironsspellbooks/capabilities/magic/MagicManager":
                    mod |= patchMagicManager(cn, emitFrames, st);
                    break;
                case "com/niko/voicespells/client/ClientCast":
                    mod |= patchVoiceSpellsClientCast(cn, emitFrames, st);
                    break;
            }
        } else if ("Malum-Suite-26.4.jar".equals(jarName)) {
            switch (clsName) {
                case "com/sammy/malum/common/recipe/spirit_repair/SpiritRepairRecipe":
                    mod |= patchMalumSpiritRepairRecipe(cn, emitFrames, st);
                    break;
                case "team/lodestar/lodestone/systems/recipe/LodestoneRecipeType":
                    mod |= patchLodestoneRecipeType(cn, emitFrames, st);
                    break;
            }
        } else if ("Occultism-Suite-26.4.jar".equals(jarName)) {
            switch (clsName) {
                case "com/klikli_dev/occultism/util/EntityUtil":
                    mod |= patchGlobalPlayerLookup(cn, "getPlayerByUuiDGlobal", emitFrames, st);
                    break;
                case "com/klikli_dev/occultism/common/item/tool/FamiliarRingItem":
                    mod |= patchOccultismFamiliarRing(cn, emitFrames, st);
                    break;
                case "com/klikli_dev/occultism/common/block/SpiritFireBlock":
                    mod |= patchOccultismSpiritFire(cn, emitFrames, st);
                    break;
            }
        } else if ("ForbiddenArcanus-Suite-26.4.jar".equals(jarName)) {
            switch (clsName) {
                case "com/stal111/forbidden_arcanus/common/block/clibano/ClibanoMainPartBlock":
                    mod |= guardBetweenClosedLoaded(cn, "dismantle", "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;)V", "net/minecraft/world/level/Level", "getBlockState", emitFrames, st);
                    break;
                case "com/stal111/forbidden_arcanus/common/item/crafting/CombineAurealTankRecipe":
                    mod |= patchCombineAurealTankRecipe(cn, emitFrames, st);
                    break;
            }
        } else if ("NaturesAura-Suite-26.4.jar".equals(jarName)) {
            if ("de/ellpeck/naturesaura/blocks/tiles/BlockEntityPotionGenerator".equals(clsName)) {
                mod |= patchPotionGeneratorMethodHandle(cn, emitFrames, st);
            }
        } else if ("goety-3.2.3.jar".equals(jarName)) {
            switch (clsName) {
                case "com/Polarice3/Goety/utils/EntityFinder":
                    mod |= patchGlobalPlayerLookup(cn, "getPlayerByUuiDGlobal", emitFrames, st);
                    break;
                case "com/Polarice3/Goety/common/ritual/Ritual":
                    mod |= guardBetweenClosedLoaded(cn, "getPedestals", "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;)Ljava/util/List;", "net/minecraft/world/level/Level", "getBlockEntity", emitFrames, st);
                    break;
                case "com/Polarice3/Goety/common/entities/hostile/Wight":
                    mod |= guardBetweenClosedLoaded(cn, "breakBlocksAround", "()V", "net/minecraft/world/level/Level", "getBlockState", emitFrames, st);
                    break;
                case "com/Polarice3/Goety/common/entities/projectiles/ScytheSlash":
                    mod |= guardBetweenClosedLoaded(cn, "tick", "()V", "net/minecraft/world/level/Level", "getBlockState", emitFrames, st);
                    break;
                case "com/Polarice3/Goety/common/blocks/entities/CursedInfuserBlockEntity":
                case "com/Polarice3/Goety/common/blocks/entities/GrimInfuserBlockEntity":
                    mod |= patchGoetyInfuserEmptyCheck(cn, emitFrames, st);
                    break;
                case "com/Polarice3/Goety/common/items/curios/WarlockGarmentItem":
                    mod |= patchGoetyWarlockGarment(cn, emitFrames, st);
                    break;
            }
        } else if ("hexerei-26.4.jar".equals(jarName)) {
            switch (clsName) {
                case "net/joefoxe/hexerei/client/renderer/entity/custom/OwlEntity":
                    mod |= patchHexereiOwlCanTeleport(cn, emitFrames, st);
                    break;
                case "net/joefoxe/hexerei/client/renderer/entity/custom/CrowEntity$LandOnOwnersShoulderGoal":
                case "net/joefoxe/hexerei/client/renderer/entity/custom/OwlEntity$LandOnOwnersShoulderGoal":
                    mod |= patchHexereiSafeOwnerServerPlayerCast(cn, emitFrames, st);
                    break;
                case "net/joefoxe/hexerei/data/recipes/DipperRecipe":
                    mod |= patchHexereiDipperRecipe(cn, emitFrames, st);
                    break;
                case "net/joefoxe/hexerei/data/recipes/DryingRackRecipe":
                    mod |= patchHexereiDryingRackRecipe(cn, emitFrames, st);
                    break;
            }
        } else if ("eidolon_repraised-26.4.jar".equals(jarName)) {
            switch (clsName) {
                case "alexthw/eidolon_repraised/common/spell/WaterSpell":
                    mod |= patchSafeAttrGetValue(cn, "cast", "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/entity/player/Player;)V", 4.5, emitFrames, st);
                    break;
                case "alexthw/eidolon_repraised/common/ritual/AllureRitual":
                case "alexthw/eidolon_repraised/common/ritual/RepellingRitual":
                    mod |= patchEidolonRitualGoalFilter(cn, emitFrames, st);
                    break;
            }
        } else if ("Tinkers-Suite-26.4.jar".equals(jarName)) {
            switch (clsName) {
                case "slimeknights/mantle/recipe/helper/RecipeHelper":
                    mod |= patchMantleRecipeHelper(cn, emitFrames, st);
                    break;
                case "slimeknights/mantle/recipe/crafting/ShapedFallbackRecipe":
                    mod |= patchMantleShapedFallback(cn, emitFrames, st);
                    break;
                case "slimeknights/tconstruct/smeltery/block/entity/module/alloying/MultiAlloyingModule":
                    mod |= patchTConMultiAlloying(cn, emitFrames, st);
                    break;
            }
        } else if ("macabre-26.4.jar".equals(jarName)) {
            switch (clsName) {
                case "com/curseforge/macabre/entity/CrackEntity$1":
                case "com/curseforge/macabre/entity/HemorEntity$1":
                case "com/curseforge/macabre/entity/LurkerEntity$1":
                case "com/curseforge/macabre/entity/RibserpentEntity$1":
                case "com/curseforge/macabre/entity/StingerEntity$1":
                    mod |= patchSafeAttrGetValue(cn, "tick", "()V", 0.25, emitFrames, st);
                    break;
                case "com/curseforge/macabrefix/MacabreMobAI":
                    mod |= guardBetweenClosedLoaded(cn, "smashThrough", "(Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/world/entity/Mob;Lnet/minecraft/world/phys/Vec3;)V", "net/minecraft/server/level/ServerLevel", "getBlockState", emitFrames, st);
                    break;
            }
        } else if ("Puffish-Suite-26.4.jar".equals(jarName)) {
            if ("net/puffish/skillsmod/impl/calculation/CalculationImpl".equals(clsName)) {
                mod |= patchPuffishCalculationImpl(cn, emitFrames, st);
            }
        } else if ("Curios-Suite-26.4.jar".equals(jarName)) {
            if ("artifacts/entity/MimicEntity$MimicMovementController".equals(clsName)) {
                mod |= patchSafeAttrGetValue(cn, "tick", "()V", 0.25, emitFrames, st);
            }
        } else if ("Darkhax-Suite-26.4.jar".equals(jarName)) {
            if ("net/darkhax/tipsmod/common/impl/client/tips/conditions/RuleGroup".equals(clsName)) {
                mod |= patchDarkhaxRuleGroup(cn, emitFrames, st);
            }
        } else if ("Placebo-Suite-26.4.jar".equals(jarName)) {
            if ("dev/shadowsoffire/placebo/json/RandomAttributeModifier".equals(clsName)) {
                mod |= patchPlaceboRandomAttributeModifier(cn, st);
            }
        }

        // Conservative zero-arg `new java.util.Random()` -> `ThreadLocalRandom.current()`
        // in hot non-<init>/<clinit> methods for Random-heavy JARs
        if ("hexerei-26.4.jar".equals(jarName)
            || "eidolon_repraised-26.4.jar".equals(jarName)
            || "macabre-26.4.jar".equals(jarName)
            || "ArsNouveau-Suite-26.4.jar".equals(jarName)
            || "IronsSpellbooks-Suite-26.4.jar".equals(jarName)
            || "goety-3.2.3.jar".equals(jarName)
            || "Malum-Suite-26.4.jar".equals(jarName)
            || "Occultism-Suite-26.4.jar".equals(jarName)) {
            int nr = replaceUnseededLocalRandom(cn);
            if (nr > 0) {
                st.newRandomReplaced += nr;
                mod = true;
            }
        }

        if (!mod) return null;

        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();

        try {
            ClassNode chk = new ClassNode(Opcodes.ASM9);
            new ClassReader(out).accept(new CheckClassAdapter(chk, false), 0);
            Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
            for (MethodNode mn : chk.methods) {
                if (mn.instructions != null && mn.instructions.size() > 0) {
                    analyzer.analyze(chk.name, mn);
                }
            }
        } catch (Throwable t) {
            st.verifierRejected++;
            System.err.println("VERIFY_FAIL " + jarName + " " + clsName + ": " + t);
            return null;
        }
        return out;
    }

    // -------------------------------------------------------------------------
    // Generic safe helpers
    // -------------------------------------------------------------------------

    /**
     * Replaces unseeded `NEW java/util/Random; DUP; INVOKESPECIAL <init>()V`
     * with `INVOKESTATIC ThreadLocalRandom.current()` in non-init/clinit methods
     * when the instance is never passed to setSeed().
     */
    private static int replaceUnseededLocalRandom(ClassNode cn) {
        int total = 0;
        for (MethodNode mn : cn.methods) {
            if ("<clinit>".equals(mn.name) || "<init>".equals(mn.name)) continue;
            if (mn.instructions == null || mn.instructions.size() < 4) continue;
            if (mn.name.startsWith("oalgo$") || mn.name.startsWith("$j25$")) continue;

            // Bail out if setSeed is invoked anywhere in this method
            boolean usesSetSeed = false;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode m && "setSeed".equals(m.name)
                    && ("java/util/Random".equals(m.owner) || "java/util/concurrent/ThreadLocalRandom".equals(m.owner))) {
                    usesSetSeed = true;
                    break;
                }
                if (n instanceof FrameNode fn) {
                    // Skip methods containing uninitialized Random in a StackMap frame
                    if (fn.local != null && fn.local.stream().anyMatch(o -> o instanceof LabelNode)) {
                        // check only if NEW Random exists
                    }
                }
            }
            if (usesSetSeed) continue;

            List<AbstractInsnNode[]> hits = new ArrayList<>();
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && "java/util/Random".equals(ti.desc)) {
                    AbstractInsnNode n1 = nextReal(ti);
                    AbstractInsnNode n2 = nextReal(n1);
                    if (n1 != null && n1.getOpcode() == Opcodes.DUP
                        && n2 instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESPECIAL
                        && "java/util/Random".equals(mi.owner) && "<init>".equals(mi.name) && "()V".equals(mi.desc)) {
                        // Make sure no LabelNode/FrameNode sits strictly between ti and n2
                        boolean clean = true;
                        for (AbstractInsnNode cur = ti.getNext(); cur != n2; cur = cur.getNext()) {
                            if (cur instanceof LabelNode || cur instanceof FrameNode) { clean = false; break; }
                        }
                        // Ensure result is NOT stored into a field (would share ThreadLocalRandom across threads!)
                        AbstractInsnNode after = nextReal(n2);
                        if (after != null && (after.getOpcode() == Opcodes.PUTFIELD || after.getOpcode() == Opcodes.PUTSTATIC || after.getOpcode() == Opcodes.ARETURN)) {
                            clean = false;
                        }
                        if (clean) hits.add(new AbstractInsnNode[]{ti, n1, n2});
                    }
                }
            }
            if (hits.isEmpty()) continue;

            // Also ensure if stored into a local var, that local var is never put into a field or returned
            Set<Integer> disallowedLocals = new HashSet<>();
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof FieldInsnNode fi && (fi.getOpcode() == Opcodes.PUTFIELD || fi.getOpcode() == Opcodes.PUTSTATIC) && fi.desc.contains("Random")) {
                    AbstractInsnNode p = prevReal(fi);
                    if (p instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD) disallowedLocals.add(vi.var);
                }
                if (n.getOpcode() == Opcodes.ARETURN) {
                    AbstractInsnNode p = prevReal(n);
                    if (p instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD) disallowedLocals.add(vi.var);
                }
            }
            for (AbstractInsnNode[] h : hits) {
                AbstractInsnNode after = nextReal(h[2]);
                if (after instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ASTORE && disallowedLocals.contains(vi.var)) {
                    continue;
                }
                mn.instructions.set(h[0], new MethodInsnNode(
                    Opcodes.INVOKESTATIC, "java/util/concurrent/ThreadLocalRandom",
                    "current", "()Ljava/util/concurrent/ThreadLocalRandom;", false));
                mn.instructions.remove(h[1]);
                mn.instructions.remove(h[2]);
                total++;
            }
        }
        return total;
    }

    /**
     * Null-guards `AttributeInstance.getValue()` calls directly following `getAttribute(Holder)`.
     */
    private static boolean patchSafeAttrGetValue(ClassNode cn, String mName, String mDesc, double defVal, boolean emitFrames, Stats st) {
        MethodNode mn = findMethod(cn, mName, mDesc);
        if (mn == null) return false;
        String helper = "oalgo$safeAttrValue";
        boolean changed = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; ) {
            AbstractInsnNode nxt = n.getNext();
            if (n instanceof MethodInsnNode mi && "getValue".equals(mi.name)
                && "net/minecraft/world/entity/ai/attributes/AttributeInstance".equals(mi.owner)
                && "()D".equals(mi.desc)) {
                AbstractInsnNode prev = prevReal(mi);
                if (prev instanceof MethodInsnNode pm && "getAttribute".equals(pm.name)
                    && pm.desc.equals("(Lnet/minecraft/core/Holder;)Lnet/minecraft/world/entity/ai/attributes/AttributeInstance;")) {
                    mn.instructions.set(mi, new MethodInsnNode(
                        Opcodes.INVOKESTATIC, cn.name, helper,
                        "(Lnet/minecraft/world/entity/ai/attributes/AttributeInstance;)D", false));
                    changed = true;
                }
            }
            n = nxt;
        }
        if (changed && !hasMethod(cn, helper)) {
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                helper, "(Lnet/minecraft/world/entity/ai/attributes/AttributeInstance;)D", null, null);
            LabelNode lNonNull = new LabelNode();
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, lNonNull));
            h.instructions.add(new LdcInsnNode(defVal));
            h.instructions.add(new InsnNode(Opcodes.DRETURN));
            h.instructions.add(lNonNull);
            if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                "net/minecraft/world/entity/ai/attributes/AttributeInstance", "getValue", "()D", false));
            h.instructions.add(new InsnNode(Opcodes.DRETURN));
            h.maxStack = 2;
            h.maxLocals = 1;
            cn.methods.add(h);
            st.notes.add(cn.name + "." + mName + ": null-safe getAttribute().getValue() (default " + defVal + ")");
        }
        return changed;
    }

    /**
     * Guards `Level.getBlockState(BlockPos)` / `Level.getBlockEntity(BlockPos)` inside a
     * `betweenClosed` loop by replacing the call with a static helper that checks
     * `level.isLoaded(pos)` first (returning `Blocks.AIR.defaultBlockState()` or `null`
     * without force-loading unloaded chunks!).
     * Zero changes to existing StackMapTables!
     */
    private static boolean guardBetweenClosedLoaded(ClassNode cn, String mName, String mDesc,
                                                    String levelOwner, String callName,
                                                    boolean emitFrames, Stats st) {
        MethodNode mn = findMethod(cn, mName, mDesc);
        if (mn == null) return false;
        boolean hasBC = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m && "net/minecraft/core/BlockPos".equals(m.owner) && "betweenClosed".equals(m.name)) {
                hasBC = true;
                break;
            }
        }
        if (!hasBC) return false;

        boolean isState = "getBlockState".equals(callName);
        String helper = isState ? "oalgo$getLoadedState" : "oalgo$getLoadedBE";
        String targetDesc = isState
            ? "(Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/state/BlockState;"
            : "(Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/entity/BlockEntity;";
        String helperDesc = isState
            ? "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/state/BlockState;"
            : "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/entity/BlockEntity;";

        boolean changed = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; ) {
            AbstractInsnNode nxt = n.getNext();
            if (n instanceof MethodInsnNode m && m.getOpcode() == Opcodes.INVOKEVIRTUAL
                && callName.equals(m.name) && targetDesc.equals(m.desc)
                && ("net/minecraft/world/level/Level".equals(m.owner) || "net/minecraft/server/level/ServerLevel".equals(m.owner))) {
                mn.instructions.set(m, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, helper, helperDesc, false));
                changed = true;
            }
            n = nxt;
        }
        if (changed && !hasMethod(cn, helper)) {
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                helper, helperDesc, null, null);
            LabelNode lLoaded = new LabelNode();
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level",
                "isLoaded", "(Lnet/minecraft/core/BlockPos;)Z", false));
            h.instructions.add(new JumpInsnNode(Opcodes.IFNE, lLoaded));
            if (isState) {
                h.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/level/block/Blocks",
                    "AIR", "Lnet/minecraft/world/level/block/Block;"));
                h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/Block",
                    "defaultBlockState", "()Lnet/minecraft/world/level/block/state/BlockState;", false));
            } else {
                h.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
            }
            h.instructions.add(new InsnNode(Opcodes.ARETURN));
            h.instructions.add(lLoaded);
            if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level",
                callName, targetDesc, false));
            h.instructions.add(new InsnNode(Opcodes.ARETURN));
            h.maxStack = 2;
            h.maxLocals = 2;
            cn.methods.add(h);
            st.notes.add(cn.name + "." + mName + ": isLoaded-guarded " + callName + " inside betweenClosed");
        }
        return changed;
    }

    // -------------------------------------------------------------------------
    // 1. ArsNouveau-Suite-26.4.jar
    // -------------------------------------------------------------------------

    private static boolean patchNearbyPlayerCache(ClassNode cn, boolean emitFrames, Stats st) {
        MethodNode mn = findMethod(cn, "isPlayerNearby", "(Lnet/minecraft/core/BlockPos;Lnet/minecraft/server/level/ServerLevel;I)Z");
        if (mn == null || hasMethod(cn, "oalgo$getCache")) return false;
        // Replace bytecodes 11..54 (containsKey + put + get) with single helper call
        AbstractInsnNode start = null;
        AbstractInsnNode endStore = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (start == null && n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETSTATIC && "levelPlayerCache".equals(fi.name)) {
                start = n;
            }
            if (start != null && n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.CHECKCAST && "com/google/common/cache/Cache".equals(ti.desc)) {
                endStore = nextReal(ti);
                break;
            }
        }
        if (start == null || !(endStore instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ASTORE)) return false;
        // Remove all insns strictly after start through checkcast (exclusive of endStore)
        AbstractInsnNode cur = start;
        while (cur != null && cur != endStore) {
            AbstractInsnNode nxt = cur.getNext();
            mn.instructions.remove(cur);
            cur = nxt;
        }
        mn.instructions.insertBefore(endStore, new VarInsnNode(Opcodes.ALOAD, 3));
        mn.instructions.insertBefore(endStore, new MethodInsnNode(
            Opcodes.INVOKESTATIC, cn.name, "oalgo$getCache",
            "(Ljava/lang/String;)Lcom/google/common/cache/Cache;", false));

        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$getCache", "(Ljava/lang/String;)Lcom/google/common/cache/Cache;", null, null);
        LabelNode lHit = new LabelNode();
        h.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "levelPlayerCache", "Ljava/util/Map;"));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        h.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "com/google/common/cache/Cache"));
        h.instructions.add(new InsnNode(Opcodes.DUP));
        h.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, lHit));
        h.instructions.add(new InsnNode(Opcodes.POP));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/google/common/cache/CacheBuilder", "newBuilder", "()Lcom/google/common/cache/CacheBuilder;", false));
        h.instructions.add(new LdcInsnNode(1000L));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/google/common/cache/CacheBuilder", "maximumSize", "(J)Lcom/google/common/cache/CacheBuilder;", false));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/google/common/cache/CacheBuilder", "build", "()Lcom/google/common/cache/Cache;", false));
        h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
        h.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "levelPlayerCache", "Ljava/util/Map;"));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "putIfAbsent", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
        h.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "com/google/common/cache/Cache"));
        h.instructions.add(new InsnNode(Opcodes.DUP));
        h.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, lHit));
        h.instructions.add(new InsnNode(Opcodes.POP));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.instructions.add(lHit);
        if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_SAME1, 0, null, 1, new Object[]{"com/google/common/cache/Cache"}));
        h.instructions.add(new InsnNode(Opcodes.ARETURN));
        h.maxStack = 3;
        h.maxLocals = 2;
        cn.methods.add(h);
        st.notes.add("NearbyPlayerCache: 3x ConcurrentHashMap lookup -> 1x get + race-safe putIfAbsent");
        return true;
    }

    private static boolean patchDispelEntityRecipe(ClassNode cn, boolean emitFrames, Stats st) {
        MethodNode mn = findMethod(cn, "matches", "(Lnet/minecraft/world/entity/LivingEntity;Lnet/minecraft/world/entity/Entity;)Z");
        if (mn == null || hasMethod(cn, "oalgo$allConditionsMatch")) return false;
        // Replace Arrays.stream(conditions).allMatch(lambda)
        AbstractInsnNode arrStream = null;
        AbstractInsnNode allMatch = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m && "java/util/Arrays".equals(m.owner) && "stream".equals(m.name)) {
                arrStream = n;
            } else if (arrStream != null && n instanceof MethodInsnNode m && "java/util/stream/Stream".equals(m.owner) && "allMatch".equals(m.name)) {
                allMatch = n;
                break;
            }
        }
        if (arrStream == null || allMatch == null) return false;
        AbstractInsnNode cur = arrStream;
        while (cur != allMatch) {
            AbstractInsnNode nxt = cur.getNext();
            mn.instructions.remove(cur);
            cur = nxt;
        }
        mn.instructions.insertBefore(allMatch, new VarInsnNode(Opcodes.ALOAD, 4));
        mn.instructions.set(allMatch, new MethodInsnNode(
            Opcodes.INVOKESTATIC, cn.name, "oalgo$allConditionsMatch",
            "([Lnet/minecraft/world/level/storage/loot/predicates/LootItemCondition;Lnet/minecraft/world/level/storage/loot/LootContext;)Z", false));

        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$allConditionsMatch", "([Lnet/minecraft/world/level/storage/loot/predicates/LootItemCondition;Lnet/minecraft/world/level/storage/loot/LootContext;)Z", null, null);
        LabelNode lLoop = new LabelNode();
        LabelNode lDone = new LabelNode();
        h.instructions.add(new InsnNode(Opcodes.ICONST_0));
        h.instructions.add(new VarInsnNode(Opcodes.ISTORE, 2));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new InsnNode(Opcodes.ARRAYLENGTH));
        h.instructions.add(new VarInsnNode(Opcodes.ISTORE, 3));
        h.instructions.add(lLoop);
        if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_APPEND, 2, new Object[]{Opcodes.INTEGER, Opcodes.INTEGER}, 0, null));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3));
        h.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
        h.instructions.add(new InsnNode(Opcodes.AALOAD));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE,
            "net/minecraft/world/level/storage/loot/predicates/LootItemCondition", "test", "(Ljava/lang/Object;)Z", true));
        LabelNode lNext = new LabelNode();
        h.instructions.add(new JumpInsnNode(Opcodes.IFNE, lNext));
        h.instructions.add(new InsnNode(Opcodes.ICONST_0));
        h.instructions.add(new InsnNode(Opcodes.IRETURN));
        h.instructions.add(lNext);
        if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        h.instructions.add(new IincInsnNode(2, 1));
        h.instructions.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
        h.instructions.add(lDone);
        if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        h.instructions.add(new InsnNode(Opcodes.ICONST_1));
        h.instructions.add(new InsnNode(Opcodes.IRETURN));
        h.maxStack = 2;
        h.maxLocals = 4;
        cn.methods.add(h);
        st.notes.add("DispelEntityRecipe.matches: Arrays.stream().allMatch() -> zero-alloc loop");
        return true;
    }

    private static boolean patchSpiritJarBehaviour(ClassNode cn, boolean emitFrames, Stats st) {
        MethodNode mn = findMethod(cn, "tick", "(Lcom/hollingsworth/arsnouveau/common/block/tile/MobJarTile;)V");
        if (mn == null || hasMethod(cn, "oalgo$findSpiritItem")) return false;
        AbstractInsnNode stCall = null, findFirst = null, aconstNull = null, orElse = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m && "java/util/List".equals(m.owner) && "stream".equals(m.name)) stCall = n;
            else if (stCall != null && n instanceof MethodInsnNode m && "java/util/stream/Stream".equals(m.owner) && "findFirst".equals(m.name)) findFirst = n;
            else if (findFirst != null && n instanceof MethodInsnNode m && "java/util/Optional".equals(m.owner) && "orElse".equals(m.name)) {
                aconstNull = prevReal(m);
                orElse = m;
                break;
            }
        }
        if (stCall == null || orElse == null || aconstNull == null || aconstNull.getOpcode() != Opcodes.ACONST_NULL) return false;
        if (findMethod(cn, "lambda$tick$0", "(Lcom/klikli_dev/occultism/common/entity/spirit/SpiritEntity;Lnet/minecraft/world/entity/item/ItemEntity;)Z") == null) return false;
        AbstractInsnNode cur = stCall;
        while (cur != orElse) {
            AbstractInsnNode nxt = cur.getNext();
            mn.instructions.remove(cur);
            cur = nxt;
        }
        mn.instructions.insertBefore(orElse, new VarInsnNode(Opcodes.ALOAD, 3));
        mn.instructions.set(orElse, new MethodInsnNode(
            Opcodes.INVOKESTATIC, cn.name, "oalgo$findSpiritItem",
            "(Ljava/util/List;Lcom/klikli_dev/occultism/common/entity/spirit/SpiritEntity;)Lnet/minecraft/world/entity/item/ItemEntity;", false));

        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$findSpiritItem", "(Ljava/util/List;Lcom/klikli_dev/occultism/common/entity/spirit/SpiritEntity;)Lnet/minecraft/world/entity/item/ItemEntity;", null, null);
        LabelNode lLoop = new LabelNode(), lDone = new LabelNode(), lNext = new LabelNode();
        h.instructions.add(new InsnNode(Opcodes.ICONST_0));
        h.instructions.add(new VarInsnNode(Opcodes.ISTORE, 2));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        h.instructions.add(new VarInsnNode(Opcodes.ISTORE, 3));
        h.instructions.add(lLoop);
        if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_APPEND, 2, new Object[]{Opcodes.INTEGER, Opcodes.INTEGER}, 0, null));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3));
        h.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        h.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/entity/item/ItemEntity"));
        h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 4));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "lambda$tick$0",
            "(Lcom/klikli_dev/occultism/common/entity/spirit/SpiritEntity;Lnet/minecraft/world/entity/item/ItemEntity;)Z", false));
        h.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lNext));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        h.instructions.add(new InsnNode(Opcodes.ARETURN));
        h.instructions.add(lNext);
        if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        h.instructions.add(new IincInsnNode(2, 1));
        h.instructions.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
        h.instructions.add(lDone);
        if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        h.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
        h.instructions.add(new InsnNode(Opcodes.ARETURN));
        h.maxStack = 2;
        h.maxLocals = 5;
        cn.methods.add(h);
        st.notes.add("SpiritJarBehaviour.tick: List.stream().filter().findFirst() -> zero-alloc loop");
        return true;
    }

    private static boolean patchPiglinBehavior(ClassNode cn, boolean emitFrames, Stats st) {
        MethodNode mn = findMethod(cn, "tick", "(Lcom/hollingsworth/arsnouveau/common/block/tile/MobJarTile;)V");
        if (mn == null || hasMethod(cn, "oalgo$findFirstItem")) return false;
        // PiglinBehavior.tick only has list.stream().findFirst() (no filter!) because predicate was already in getEntitiesOfClass
        AbstractInsnNode stCall = null, findFirst = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m && "java/util/List".equals(m.owner) && "stream".equals(m.name)) {
                AbstractInsnNode n1 = nextReal(m);
                if (n1 instanceof MethodInsnNode m2 && "java/util/stream/Stream".equals(m2.owner) && "findFirst".equals(m2.name)) {
                    stCall = m;
                    findFirst = m2;
                    break;
                }
            }
        }
        if (stCall == null || findFirst == null) return false;
        mn.instructions.remove(stCall);
        mn.instructions.set(findFirst, new MethodInsnNode(
            Opcodes.INVOKESTATIC, cn.name, "oalgo$findFirstItem", "(Ljava/util/List;)Ljava/util/Optional;", false));

        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$findFirstItem", "(Ljava/util/List;)Ljava/util/Optional;", null, null);
        LabelNode lEmpty = new LabelNode();
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
        h.instructions.add(new JumpInsnNode(Opcodes.IFNE, lEmpty));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new InsnNode(Opcodes.ICONST_0));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Optional", "ofNullable", "(Ljava/lang/Object;)Ljava/util/Optional;", false));
        h.instructions.add(new InsnNode(Opcodes.ARETURN));
        h.instructions.add(lEmpty);
        if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Optional", "empty", "()Ljava/util/Optional;", false));
        h.instructions.add(new InsnNode(Opcodes.ARETURN));
        h.maxStack = 2;
        h.maxLocals = 1;
        cn.methods.add(h);
        st.notes.add("PiglinBehavior.tick: List.stream().findFirst() -> O(1) get(0)");
        return true;
    }

    private static boolean patchRitualHealing(ClassNode cn, boolean emitFrames, Stats st) {
        MethodNode mn = findMethod(cn, "tick", "()V");
        if (mn == null || hasMethod(cn, "oalgo$findFirstPlayer")) return false;
        AbstractInsnNode stCall = null, findFirst = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m && "java/util/List".equals(m.owner) && "stream".equals(m.name)) stCall = m;
            else if (stCall != null && n instanceof MethodInsnNode m && "java/util/stream/Stream".equals(m.owner) && "findFirst".equals(m.name)) {
                findFirst = m;
                break;
            }
        }
        if (stCall == null || findFirst == null) return false;
        AbstractInsnNode cur = stCall;
        while (cur != findFirst) {
            AbstractInsnNode nxt = cur.getNext();
            mn.instructions.remove(cur);
            cur = nxt;
        }
        mn.instructions.set(findFirst, new MethodInsnNode(
            Opcodes.INVOKESTATIC, cn.name, "oalgo$findFirstPlayer", "(Ljava/util/List;)Ljava/util/Optional;", false));

        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$findFirstPlayer", "(Ljava/util/List;)Ljava/util/Optional;", null, null);
        LabelNode lLoop = new LabelNode(), lDone = new LabelNode(), lNext = new LabelNode();
        h.instructions.add(new InsnNode(Opcodes.ICONST_0));
        h.instructions.add(new VarInsnNode(Opcodes.ISTORE, 1));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        h.instructions.add(new VarInsnNode(Opcodes.ISTORE, 2));
        h.instructions.add(lLoop);
        if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_APPEND, 2, new Object[]{Opcodes.INTEGER, Opcodes.INTEGER}, 0, null));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
        h.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        h.instructions.add(new InsnNode(Opcodes.DUP));
        h.instructions.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/world/entity/player/Player"));
        h.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lNext));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Optional", "of", "(Ljava/lang/Object;)Ljava/util/Optional;", false));
        h.instructions.add(new InsnNode(Opcodes.ARETURN));
        h.instructions.add(lNext);
        if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_SAME1, 0, null, 1, new Object[]{"java/lang/Object"}));
        h.instructions.add(new InsnNode(Opcodes.POP));
        h.instructions.add(new IincInsnNode(1, 1));
        h.instructions.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
        h.instructions.add(lDone);
        if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Optional", "empty", "()Ljava/util/Optional;", false));
        h.instructions.add(new InsnNode(Opcodes.ARETURN));
        h.maxStack = 3;
        h.maxLocals = 3;
        cn.methods.add(h);
        st.notes.add("RitualHealing.tick: List.stream().filter().findFirst() -> zero-alloc loop");
        return true;
    }

    private static boolean patchRitualScrying(ClassNode cn, boolean emitFrames, Stats st) {
        MethodNode mn = findMethod(cn, "tick", "()V");
        if (mn == null || hasMethod(cn, "oalgo$findScryItem")) return false;
        if (findMethod(cn, "lambda$tick$0", "(Lnet/minecraft/world/item/ItemStack;)Z") == null) return false;
        if (findMethod(cn, "lambda$tick$1", "(Lnet/minecraft/world/item/ItemStack;Lcom/hollingsworth/arsnouveau/common/crafting/recipes/ScryRitualRecipe;)Z") == null) return false;

        boolean changed = false;
        // Stream 1: getConsumedItems().stream().filter(lambda$tick$0).findFirst()
        // Stream 2: ScryRitualRegistry.getRecipes().stream().filter(lambda$tick$1).findFirst()
        int idx = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; ) {
            AbstractInsnNode nxt = n.getNext();
            if (n instanceof MethodInsnNode m && "java/util/List".equals(m.owner) && "stream".equals(m.name)) {
                AbstractInsnNode indy = nextReal(m);
                AbstractInsnNode flt = nextReal(indy);
                AbstractInsnNode ff = nextReal(flt);
                if (indy instanceof InvokeDynamicInsnNode && flt instanceof MethodInsnNode fm && "filter".equals(fm.name)
                    && ff instanceof MethodInsnNode ffm && "findFirst".equals(ffm.name)) {
                    if (idx == 0) {
                        mn.instructions.remove(m);
                        mn.instructions.remove(indy);
                        mn.instructions.remove(flt);
                        mn.instructions.set(ff, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name,
                            "oalgo$findScryItem", "(Ljava/util/List;)Ljava/util/Optional;", false));
                        changed = true;
                    } else if (idx == 1) {
                        mn.instructions.remove(m);
                        mn.instructions.remove(indy);
                        mn.instructions.remove(flt);
                        // Stack currently has [recipesList, this, itemStack] — helper takes (List, RitualScrying, ItemStack)
                        // Wait: indy captured (this, itemStack), so before `m` was `recipesList`, and between `m` and `flt` were ALOAD 0, ALOAD 2!
                        // Move them? No, removing `indy` leaves `ALOAD 0, ALOAD 2` on stack right after `recipesList`!
                        mn.instructions.set(ff, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name,
                            "oalgo$findScryRecipe", "(Ljava/util/List;Lcom/hollingsworth/arsnouveau/common/ritual/RitualScrying;Lnet/minecraft/world/item/ItemStack;)Ljava/util/Optional;", false));
                        changed = true;
                    }
                    idx++;
                } else {
                    // Check if ALOAD 0, ALOAD 2 sit between stream and indy
                    AbstractInsnNode a0 = nextReal(m);
                    AbstractInsnNode a2 = nextReal(a0);
                    AbstractInsnNode indy2 = nextReal(a2);
                    AbstractInsnNode flt2 = nextReal(indy2);
                    AbstractInsnNode ff2 = nextReal(flt2);
                    if (idx == 1 && indy2 instanceof InvokeDynamicInsnNode && flt2 instanceof MethodInsnNode fm2 && "filter".equals(fm2.name)
                        && ff2 instanceof MethodInsnNode ffm2 && "findFirst".equals(ffm2.name)) {
                        mn.instructions.remove(m);
                        mn.instructions.remove(indy2);
                        mn.instructions.remove(flt2);
                        mn.instructions.set(ff2, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name,
                            "oalgo$findScryRecipe", "(Ljava/util/List;Lcom/hollingsworth/arsnouveau/common/ritual/RitualScrying;Lnet/minecraft/world/item/ItemStack;)Ljava/util/Optional;", false));
                        changed = true;
                        idx++;
                    }
                }
            }
            n = nxt;
        }
        if (!changed) return false;

        MethodNode h1 = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$findScryItem", "(Ljava/util/List;)Ljava/util/Optional;", null, null);
        LabelNode l1 = new LabelNode(), l1d = new LabelNode(), l1n = new LabelNode();
        h1.instructions.add(new InsnNode(Opcodes.ICONST_0));
        h1.instructions.add(new VarInsnNode(Opcodes.ISTORE, 1));
        h1.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h1.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        h1.instructions.add(new VarInsnNode(Opcodes.ISTORE, 2));
        h1.instructions.add(l1);
        if (emitFrames) h1.instructions.add(new FrameNode(Opcodes.F_APPEND, 2, new Object[]{Opcodes.INTEGER, Opcodes.INTEGER}, 0, null));
        h1.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
        h1.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
        h1.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, l1d));
        h1.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h1.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
        h1.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        h1.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/item/ItemStack"));
        h1.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
        h1.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        h1.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "lambda$tick$0", "(Lnet/minecraft/world/item/ItemStack;)Z", false));
        h1.instructions.add(new JumpInsnNode(Opcodes.IFEQ, l1n));
        h1.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        h1.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Optional", "of", "(Ljava/lang/Object;)Ljava/util/Optional;", false));
        h1.instructions.add(new InsnNode(Opcodes.ARETURN));
        h1.instructions.add(l1n);
        if (emitFrames) h1.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        h1.instructions.add(new IincInsnNode(1, 1));
        h1.instructions.add(new JumpInsnNode(Opcodes.GOTO, l1));
        h1.instructions.add(l1d);
        if (emitFrames) h1.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        h1.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Optional", "empty", "()Ljava/util/Optional;", false));
        h1.instructions.add(new InsnNode(Opcodes.ARETURN));
        h1.maxStack = 2;
        h1.maxLocals = 4;
        cn.methods.add(h1);

        if (idx >= 2) {
            MethodNode h2 = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                "oalgo$findScryRecipe", "(Ljava/util/List;Lcom/hollingsworth/arsnouveau/common/ritual/RitualScrying;Lnet/minecraft/world/item/ItemStack;)Ljava/util/Optional;", null, null);
            LabelNode l2 = new LabelNode(), l2d = new LabelNode(), l2n = new LabelNode();
            h2.instructions.add(new InsnNode(Opcodes.ICONST_0));
            h2.instructions.add(new VarInsnNode(Opcodes.ISTORE, 3));
            h2.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h2.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
            h2.instructions.add(new VarInsnNode(Opcodes.ISTORE, 4));
            h2.instructions.add(l2);
            if (emitFrames) h2.instructions.add(new FrameNode(Opcodes.F_APPEND, 2, new Object[]{Opcodes.INTEGER, Opcodes.INTEGER}, 0, null));
            h2.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3));
            h2.instructions.add(new VarInsnNode(Opcodes.ILOAD, 4));
            h2.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, l2d));
            h2.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h2.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3));
            h2.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
            h2.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "com/hollingsworth/arsnouveau/common/crafting/recipes/ScryRitualRecipe"));
            h2.instructions.add(new VarInsnNode(Opcodes.ASTORE, 5));
            h2.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            h2.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            h2.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
            h2.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name, "lambda$tick$1",
                "(Lnet/minecraft/world/item/ItemStack;Lcom/hollingsworth/arsnouveau/common/crafting/recipes/ScryRitualRecipe;)Z", false));
            h2.instructions.add(new JumpInsnNode(Opcodes.IFEQ, l2n));
            h2.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
            h2.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Optional", "of", "(Ljava/lang/Object;)Ljava/util/Optional;", false));
            h2.instructions.add(new InsnNode(Opcodes.ARETURN));
            h2.instructions.add(l2n);
            if (emitFrames) h2.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
            h2.instructions.add(new IincInsnNode(3, 1));
            h2.instructions.add(new JumpInsnNode(Opcodes.GOTO, l2));
            h2.instructions.add(l2d);
            if (emitFrames) h2.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
            h2.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Optional", "empty", "()Ljava/util/Optional;", false));
            h2.instructions.add(new InsnNode(Opcodes.ARETURN));
            h2.maxStack = 3;
            h2.maxLocals = 6;
            cn.methods.add(h2);
        }
        st.notes.add("RitualScrying.tick: " + idx + "x List.stream().filter().findFirst() -> zero-alloc loop");
        return true;
    }

    // -------------------------------------------------------------------------
    // 2. IronsSpellbooks-Suite-26.4.jar
    // -------------------------------------------------------------------------

    private static boolean patchEnderChain(ClassNode cn, Stats st) {
        MethodNode mn = findMethod(cn, "applyRestraint", "(Lnet/minecraft/world/entity/Entity;)V");
        if (mn == null) return false;
        // Remove dead `restraint.multiply(restraint);` (ALOAD 3; ALOAD 3; INVOKEVIRTUAL Vec3.multiply(Vec3)Vec3; POP)
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "net/minecraft/world/phys/Vec3".equals(mi.owner)
                && "multiply".equals(mi.name) && "(Lnet/minecraft/world/phys/Vec3;)Lnet/minecraft/world/phys/Vec3;".equals(mi.desc)) {
                AbstractInsnNode p1 = prevReal(mi);
                AbstractInsnNode p2 = prevReal(p1);
                AbstractInsnNode nx = nextReal(mi);
                if (p1 instanceof VarInsnNode v1 && v1.getOpcode() == Opcodes.ALOAD
                    && p2 instanceof VarInsnNode v2 && v2.getOpcode() == Opcodes.ALOAD && v1.var == v2.var
                    && nx != null && nx.getOpcode() == Opcodes.POP) {
                    mn.instructions.remove(p2);
                    mn.instructions.remove(p1);
                    mn.instructions.remove(mi);
                    mn.instructions.remove(nx);
                    st.notes.add("EnderChain.applyRestraint: removed dead Vec3.multiply(Vec3) garbage alloc");
                    return true;
                }
            }
        }
        return false;
    }

    private static boolean patchPlayerCooldowns(ClassNode cn, boolean emitFrames, Stats st) {
        MethodNode mn = findMethod(cn, "tick", "(I)V");
        if (mn == null || hasMethod(cn, "oalgo$tickCooldowns")) return false;
        boolean hasStream = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m && "stream".equals(m.name)) { hasStream = true; break; }
        }
        if (!hasStream) return false;
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) mn.localVariables.clear();
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "oalgo$tickCooldowns", "(I)V", false));
        mn.instructions.add(new InsnNode(Opcodes.RETURN));

        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC, "oalgo$tickCooldowns", "(I)V", null, null);
        LabelNode lEmpty = new LabelNode(), lLoop = new LabelNode(), lDone = new LabelNode();
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "spellCooldowns", "Ljava/util/Map;"));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "isEmpty", "()Z", true));
        h.instructions.add(new JumpInsnNode(Opcodes.IFNE, lEmpty));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "spellCooldowns", "Ljava/util/Map;"));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "entrySet", "()Ljava/util/Set;", true));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "iterator", "()Ljava/util/Iterator;", true));
        h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
        h.instructions.add(lLoop);
        if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_APPEND, 1, new Object[]{"java/util/Iterator"}, 0, null));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        h.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lDone));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        h.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/Map$Entry"));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map$Entry", "getValue", "()Ljava/lang/Object;", true));
        h.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "io/redspace/ironsspellbooks/capabilities/magic/CooldownInstance"));
        h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "decrementCooldown",
            "(Lio/redspace/ironsspellbooks/capabilities/magic/CooldownInstance;I)Z", false));
        h.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lLoop));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "remove", "()V", true));
        h.instructions.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
        h.instructions.add(lDone);
        if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_CHOP, 1, null, 0, null));
        h.instructions.add(lEmpty);
        if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        h.instructions.add(new InsnNode(Opcodes.RETURN));
        h.maxStack = 3;
        h.maxLocals = 4;
        cn.methods.add(h);
        st.notes.add("PlayerCooldowns.tick: stream().filter().toList().forEach() -> zero-alloc Iterator");
        return true;
    }

    private static boolean patchPlayerRecasts(ClassNode cn, boolean emitFrames, Stats st) {
        MethodNode mn = findMethod(cn, "tick", "(I)V");
        if (mn == null || hasMethod(cn, "oalgo$tickRecasts")) return false;
        boolean hasStream = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m && "stream".equals(m.name)) { hasStream = true; break; }
        }
        if (!hasStream) return false;
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) mn.localVariables.clear();
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "oalgo$tickRecasts", "(I)V", false));
        mn.instructions.add(new InsnNode(Opcodes.RETURN));

        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC, "oalgo$tickRecasts", "(I)V", null, null);
        LabelNode lRet = new LabelNode(), lLoop = new LabelNode(), lNext = new LabelNode(), lRemCheck = new LabelNode(), lRemLoop = new LabelNode();
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "serverPlayer", "Lnet/minecraft/server/level/ServerPlayer;"));
        h.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "serverPlayer", "Lnet/minecraft/server/level/ServerPlayer;"));
        h.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/server/level/ServerPlayer", "level", "Lnet/minecraft/world/level/Level;"));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "getGameTime", "()J", false));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
        h.instructions.add(new InsnNode(Opcodes.I2L));
        h.instructions.add(new InsnNode(Opcodes.LREM));
        h.instructions.add(new InsnNode(Opcodes.LCONST_0));
        h.instructions.add(new InsnNode(Opcodes.LCMP));
        h.instructions.add(new JumpInsnNode(Opcodes.IFNE, lRet));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "recastLookup", "Ljava/util/Map;"));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "isEmpty", "()Z", true));
        h.instructions.add(new JumpInsnNode(Opcodes.IFNE, lRet));
        h.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
        h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2)); // lazy ArrayList expired
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "recastLookup", "Ljava/util/Map;"));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "values", "()Ljava/util/Collection;", true));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "iterator", "()Ljava/util/Iterator;", true));
        h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
        h.instructions.add(lLoop);
        if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_APPEND, 2, new Object[]{"java/util/ArrayList", "java/util/Iterator"}, 0, null));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        h.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lRemCheck));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        h.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "io/redspace/ironsspellbooks/capabilities/magic/RecastInstance"));
        h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 4));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        h.instructions.add(new InsnNode(Opcodes.DUP));
        h.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, "io/redspace/ironsspellbooks/capabilities/magic/RecastInstance", "remainingTicks", "I"));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
        h.instructions.add(new InsnNode(Opcodes.ISUB));
        h.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, "io/redspace/ironsspellbooks/capabilities/magic/RecastInstance", "remainingTicks", "I"));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        h.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, "io/redspace/ironsspellbooks/capabilities/magic/RecastInstance", "remainingTicks", "I"));
        h.instructions.add(new JumpInsnNode(Opcodes.IFGT, lNext));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        LabelNode lListOk = new LabelNode();
        h.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, lListOk));
        h.instructions.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        h.instructions.add(new InsnNode(Opcodes.DUP));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false));
        h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
        h.instructions.add(lListOk);
        if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_APPEND, 1, new Object[]{"io/redspace/ironsspellbooks/capabilities/magic/RecastInstance"}, 0, null));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
        h.instructions.add(new InsnNode(Opcodes.POP));
        h.instructions.add(lNext);
        if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_CHOP, 1, null, 0, null));
        h.instructions.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
        h.instructions.add(lRemCheck);
        if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_CHOP, 1, null, 0, null));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        h.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        h.instructions.add(new InsnNode(Opcodes.ICONST_0));
        h.instructions.add(new VarInsnNode(Opcodes.ISTORE, 3));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "size", "()I", false));
        h.instructions.add(new VarInsnNode(Opcodes.ISTORE, 4));
        h.instructions.add(lRemLoop);
        if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_APPEND, 2, new Object[]{Opcodes.INTEGER, Opcodes.INTEGER}, 0, null));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 4));
        h.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lRet));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "get", "(I)Ljava/lang/Object;", false));
        h.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "io/redspace/ironsspellbooks/capabilities/magic/RecastInstance"));
        h.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "io/redspace/ironsspellbooks/capabilities/magic/RecastResult", "TIMEOUT",
            "Lio/redspace/ironsspellbooks/capabilities/magic/RecastResult;"));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "removeRecast",
            "(Lio/redspace/ironsspellbooks/capabilities/magic/RecastInstance;Lio/redspace/ironsspellbooks/capabilities/magic/RecastResult;)V", false));
        h.instructions.add(new IincInsnNode(3, 1));
        h.instructions.add(new JumpInsnNode(Opcodes.GOTO, lRemLoop));
        h.instructions.add(lRet);
        if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{cn.name, Opcodes.INTEGER}, 0, new Object[]{}));
        h.instructions.add(new InsnNode(Opcodes.RETURN));
        h.maxStack = 4;
        h.maxLocals = 5;
        cn.methods.add(h);
        st.notes.add("PlayerRecasts.tick: stream().filter().toList().forEach() -> zero-alloc lazy removal");
        return true;
    }

    private static boolean patchPortalManager(ClassNode cn, boolean emitFrames, Stats st) {
        MethodNode mn = findMethod(cn, "processCooldownTick", "(Ljava/util/UUID;I)V");
        if (mn == null || hasMethod(cn, "oalgo$tickPortalCooldowns")) return false;
        boolean hasStream = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m && "stream".equals(m.name)) { hasStream = true; break; }
        }
        if (!hasStream) return false;
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) mn.localVariables.clear();
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "oalgo$tickPortalCooldowns", "(Ljava/util/UUID;I)V", false));
        mn.instructions.add(new InsnNode(Opcodes.RETURN));

        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC, "oalgo$tickPortalCooldowns", "(Ljava/util/UUID;I)V", null, null);
        LabelNode lRet = new LabelNode(), lLoop = new LabelNode();
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "cooldownLookup", "Ljava/util/HashMap;"));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/HashMap", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        h.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/HashMap"));
        h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        h.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/HashMap", "isEmpty", "()Z", false));
        h.instructions.add(new JumpInsnNode(Opcodes.IFNE, lRet));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/HashMap", "entrySet", "()Ljava/util/Set;", false));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "iterator", "()Ljava/util/Iterator;", true));
        h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 4));
        h.instructions.add(lLoop);
        if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_APPEND, 2, new Object[]{"java/util/HashMap", "java/util/Iterator"}, 0, null));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        h.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        h.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/Map$Entry"));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map$Entry", "getValue", "()Ljava/lang/Object;", true));
        h.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/concurrent/atomic/AtomicInteger"));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/concurrent/atomic/AtomicInteger", "addAndGet", "(I)I", false));
        h.instructions.add(new JumpInsnNode(Opcodes.IFGT, lLoop));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "remove", "()V", true));
        h.instructions.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
        h.instructions.add(lRet);
        if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{cn.name, "java/util/UUID", Opcodes.INTEGER}, 0, new Object[]{}));
        h.instructions.add(new InsnNode(Opcodes.RETURN));
        h.maxStack = 2;
        h.maxLocals = 5;
        cn.methods.add(h);
        st.notes.add("PortalManager.processCooldownTick: stream().filter().toList() -> zero-alloc Iterator");
        return true;
    }

    private static boolean patchMagicManager(ClassNode cn, boolean emitFrames, Stats st) {
        MethodNode mn = findMethod(cn, "tick", "(Lnet/minecraft/world/level/Level;)V");
        if (mn == null || hasMethod(cn, "oalgo$tickPlayers")) return false;
        if (findMethod(cn, "lambda$tick$0", "(ZLnet/minecraft/world/entity/player/Player;)V") == null) return false;
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) mn.localVariables.clear();
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "oalgo$tickPlayers", "(Lnet/minecraft/world/level/Level;)V", false));
        mn.instructions.add(new InsnNode(Opcodes.RETURN));

        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC, "oalgo$tickPlayers", "(Lnet/minecraft/world/level/Level;)V", null, null);
        LabelNode lRet = new LabelNode(), lLoop = new LabelNode();
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "players", "()Ljava/util/List;", false));
        h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
        h.instructions.add(new JumpInsnNode(Opcodes.IFNE, lRet));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "getServer", "()Lnet/minecraft/server/MinecraftServer;", false));
        h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        h.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/MinecraftServer", "getTickCount", "()I", false));
        h.instructions.add(new IntInsnNode(Opcodes.BIPUSH, 10));
        h.instructions.add(new InsnNode(Opcodes.IREM));
        LabelNode lNotTen = new LabelNode(), lGotFlag = new LabelNode();
        h.instructions.add(new JumpInsnNode(Opcodes.IFNE, lNotTen));
        h.instructions.add(new InsnNode(Opcodes.ICONST_1));
        h.instructions.add(new JumpInsnNode(Opcodes.GOTO, lGotFlag));
        h.instructions.add(lNotTen);
        if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_APPEND, 2, new Object[]{"java/util/List", "net/minecraft/server/MinecraftServer"}, 0, null));
        h.instructions.add(new InsnNode(Opcodes.ICONST_0));
        h.instructions.add(lGotFlag);
        if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_SAME1, 0, null, 1, new Object[]{Opcodes.INTEGER}));
        h.instructions.add(new VarInsnNode(Opcodes.ISTORE, 4));
        h.instructions.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        h.instructions.add(new InsnNode(Opcodes.DUP));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "(Ljava/util/Collection;)V", false));
        h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 5));
        h.instructions.add(new InsnNode(Opcodes.ICONST_0));
        h.instructions.add(new VarInsnNode(Opcodes.ISTORE, 6));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "size", "()I", false));
        h.instructions.add(new VarInsnNode(Opcodes.ISTORE, 7));
        h.instructions.add(lLoop);
        if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_APPEND, 3, new Object[]{Opcodes.INTEGER, "java/util/ArrayList", Opcodes.INTEGER}, 0, null));
        // Oops: we also have local 7 (int size), so emit F_FULL for 100% precision
        if (emitFrames) {
            h.instructions.remove(h.instructions.getLast());
            h.instructions.add(new FrameNode(Opcodes.F_FULL, 8,
                new Object[]{cn.name, "net/minecraft/world/level/Level", "java/util/List", "net/minecraft/server/MinecraftServer",
                    Opcodes.INTEGER, "java/util/ArrayList", Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
        }
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 6));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 7));
        h.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lRet));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 4));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 6));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "get", "(I)Ljava/lang/Object;", false));
        h.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/entity/player/Player"));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name, "lambda$tick$0",
            "(ZLnet/minecraft/world/entity/player/Player;)V", false));
        h.instructions.add(new IincInsnNode(6, 1));
        h.instructions.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
        h.instructions.add(lRet);
        if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{cn.name, "net/minecraft/world/level/Level"}, 0, new Object[]{}));
        h.instructions.add(new InsnNode(Opcodes.RETURN));
        h.maxStack = 4;
        h.maxLocals = 8;
        cn.methods.add(h);
        st.notes.add("MagicManager.tick: empty-dim early-out + null server guard + streamless snapshot loop");
        return true;
    }

    private static boolean patchVoiceSpellsClientCast(ClassNode cn, boolean emitFrames, Stats st) {
        MethodNode mn = findMethod(cn, "tryCast", "(Lnet/minecraft/resources/Identifier;)Z");
        if (mn == null || hasField(cn, "oalgo$init")) return false;
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE | Opcodes.ACC_SYNTHETIC, "oalgo$init", "Z", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, "oalgo$ssmCtor", "Ljava/lang/reflect/Constructor;", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, "oalgo$getCount", "Ljava/lang/reflect/Method;", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, "oalgo$getData", "Ljava/lang/reflect/Method;", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, "oalgo$getSpell", "Ljava/lang/reflect/Method;", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, "oalgo$getSpellId", "Ljava/lang/reflect/Method;", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, "oalgo$qcCtor", "Ljava/lang/reflect/Constructor;", null, null));

        // Rewrite tryCast to use cached Constructors/Methods (zero Class.forName/getMethod on repeat casts)
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) mn.localVariables.clear();
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$tryCastCached", "(Lnet/minecraft/resources/Identifier;)Z", false));
        mn.instructions.add(new InsnNode(Opcodes.IRETURN));

        // Helper oalgo$tryCastCached
        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$tryCastCached", "(Lnet/minecraft/resources/Identifier;)Z", null, null);
        LabelNode lTryStart = new LabelNode(), lTryEnd = new LabelNode(), lCatch = new LabelNode();
        LabelNode lOkInit = new LabelNode(), lLoop = new LabelNode(), lNext = new LabelNode();
        h.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, "java/lang/Throwable"));
        h.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "java/lang/Boolean", "FALSE", "Ljava/lang/Boolean;"));
        h.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "available", "Ljava/lang/Boolean;"));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Boolean", "equals", "(Ljava/lang/Object;)Z", false));
        LabelNode lNotFalse = new LabelNode();
        h.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lNotFalse));
        h.instructions.add(new InsnNode(Opcodes.ICONST_0));
        h.instructions.add(new InsnNode(Opcodes.IRETURN));
        h.instructions.add(lNotFalse);
        if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        h.instructions.add(lTryStart);
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/client/Minecraft", "getInstance", "()Lnet/minecraft/client/Minecraft;", false));
        h.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/client/Minecraft", "player", "Lnet/minecraft/client/player/LocalPlayer;"));
        h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        LabelNode lHasPlayer = new LabelNode();
        h.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, lHasPlayer));
        h.instructions.add(new InsnNode(Opcodes.ICONST_0));
        h.instructions.add(new InsnNode(Opcodes.IRETURN));
        h.instructions.add(lHasPlayer);
        if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_APPEND, 1, new Object[]{"net/minecraft/client/player/LocalPlayer"}, 0, null));
        h.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$init", "Z"));
        h.instructions.add(new JumpInsnNode(Opcodes.IFNE, lOkInit));
        // Resolve & cache once
        h.instructions.add(new LdcInsnNode("io.redspace.ironsspellbooks.api.magic.SpellSelectionManager"));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Class", "forName", "(Ljava/lang/String;)Ljava/lang/Class;", false));
        h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
        h.instructions.add(new LdcInsnNode("io.redspace.ironsspellbooks.api.spells.SpellData"));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Class", "forName", "(Ljava/lang/String;)Ljava/lang/Class;", false));
        h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
        h.instructions.add(new LdcInsnNode("io.redspace.ironsspellbooks.api.spells.AbstractSpell"));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Class", "forName", "(Ljava/lang/String;)Ljava/lang/Class;", false));
        h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 4));
        h.instructions.add(new LdcInsnNode("io.redspace.ironsspellbooks.network.casting.QuickCastPacket"));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Class", "forName", "(Ljava/lang/String;)Ljava/lang/Class;", false));
        h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 5));
        // ssmCtor
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        h.instructions.add(new InsnNode(Opcodes.ICONST_1));
        h.instructions.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Class"));
        h.instructions.add(new InsnNode(Opcodes.DUP));
        h.instructions.add(new InsnNode(Opcodes.ICONST_0));
        h.instructions.add(new LdcInsnNode(Type.getType("Lnet/minecraft/world/entity/player/Player;")));
        h.instructions.add(new InsnNode(Opcodes.AASTORE));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getConstructor", "([Ljava/lang/Class;)Ljava/lang/reflect/Constructor;", false));
        h.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "oalgo$ssmCtor", "Ljava/lang/reflect/Constructor;"));
        // getSpellCount
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        h.instructions.add(new LdcInsnNode("getSpellCount"));
        h.instructions.add(new InsnNode(Opcodes.ICONST_0));
        h.instructions.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Class"));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getMethod", "(Ljava/lang/String;[Ljava/lang/Class;)Ljava/lang/reflect/Method;", false));
        h.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "oalgo$getCount", "Ljava/lang/reflect/Method;"));
        // getSpellData(int)
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        h.instructions.add(new LdcInsnNode("getSpellData"));
        h.instructions.add(new InsnNode(Opcodes.ICONST_1));
        h.instructions.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Class"));
        h.instructions.add(new InsnNode(Opcodes.DUP));
        h.instructions.add(new InsnNode(Opcodes.ICONST_0));
        h.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "java/lang/Integer", "TYPE", "Ljava/lang/Class;"));
        h.instructions.add(new InsnNode(Opcodes.AASTORE));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getMethod", "(Ljava/lang/String;[Ljava/lang/Class;)Ljava/lang/reflect/Method;", false));
        h.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "oalgo$getData", "Ljava/lang/reflect/Method;"));
        // getSpell
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        h.instructions.add(new LdcInsnNode("getSpell"));
        h.instructions.add(new InsnNode(Opcodes.ICONST_0));
        h.instructions.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Class"));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getMethod", "(Ljava/lang/String;[Ljava/lang/Class;)Ljava/lang/reflect/Method;", false));
        h.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "oalgo$getSpell", "Ljava/lang/reflect/Method;"));
        // getSpellId
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        h.instructions.add(new LdcInsnNode("getSpellId"));
        h.instructions.add(new InsnNode(Opcodes.ICONST_0));
        h.instructions.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Class"));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getMethod", "(Ljava/lang/String;[Ljava/lang/Class;)Ljava/lang/reflect/Method;", false));
        h.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "oalgo$getSpellId", "Ljava/lang/reflect/Method;"));
        // qcCtor(int)
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
        h.instructions.add(new InsnNode(Opcodes.ICONST_1));
        h.instructions.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Class"));
        h.instructions.add(new InsnNode(Opcodes.DUP));
        h.instructions.add(new InsnNode(Opcodes.ICONST_0));
        h.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "java/lang/Integer", "TYPE", "Ljava/lang/Class;"));
        h.instructions.add(new InsnNode(Opcodes.AASTORE));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getConstructor", "([Ljava/lang/Class;)Ljava/lang/reflect/Constructor;", false));
        h.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "oalgo$qcCtor", "Ljava/lang/reflect/Constructor;"));
        h.instructions.add(new InsnNode(Opcodes.ICONST_1));
        h.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "oalgo$init", "Z"));

        h.instructions.add(lOkInit);
        if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        h.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$ssmCtor", "Ljava/lang/reflect/Constructor;"));
        h.instructions.add(new InsnNode(Opcodes.ICONST_1));
        h.instructions.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Object"));
        h.instructions.add(new InsnNode(Opcodes.DUP));
        h.instructions.add(new InsnNode(Opcodes.ICONST_0));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.instructions.add(new InsnNode(Opcodes.AASTORE));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/reflect/Constructor", "newInstance", "([Ljava/lang/Object;)Ljava/lang/Object;", false));
        h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2)); // ssm
        h.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$getCount", "Ljava/lang/reflect/Method;"));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        h.instructions.add(new InsnNode(Opcodes.ICONST_0));
        h.instructions.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Object"));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/reflect/Method", "invoke", "(Ljava/lang/Object;[Ljava/lang/Object;)Ljava/lang/Object;", false));
        h.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Integer"));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Integer", "intValue", "()I", false));
        h.instructions.add(new VarInsnNode(Opcodes.ISTORE, 3)); // count
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3));
        LabelNode lHasSpells = new LabelNode();
        h.instructions.add(new JumpInsnNode(Opcodes.IFGT, lHasSpells));
        h.instructions.add(new InsnNode(Opcodes.ICONST_0));
        h.instructions.add(new InsnNode(Opcodes.IRETURN));
        h.instructions.add(lHasSpells);
        if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_APPEND, 2, new Object[]{"java/lang/Object", Opcodes.INTEGER}, 0, null));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/resources/Identifier", "toString", "()Ljava/lang/String;", false));
        h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 4)); // targetId
        h.instructions.add(new InsnNode(Opcodes.ICONST_0));
        h.instructions.add(new VarInsnNode(Opcodes.ISTORE, 5)); // i
        LabelNode lEndLoop = new LabelNode();
        h.instructions.add(lLoop);
        if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_APPEND, 2, new Object[]{"java/lang/String", Opcodes.INTEGER}, 0, null));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 5));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3));
        h.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lEndLoop));
        h.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$getData", "Ljava/lang/reflect/Method;"));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        h.instructions.add(new InsnNode(Opcodes.ICONST_1));
        h.instructions.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Object"));
        h.instructions.add(new InsnNode(Opcodes.DUP));
        h.instructions.add(new InsnNode(Opcodes.ICONST_0));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 5));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Integer", "valueOf", "(I)Ljava/lang/Integer;", false));
        h.instructions.add(new InsnNode(Opcodes.AASTORE));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/reflect/Method", "invoke", "(Ljava/lang/Object;[Ljava/lang/Object;)Ljava/lang/Object;", false));
        h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 6));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 6));
        h.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lNext));
        h.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$getSpell", "Ljava/lang/reflect/Method;"));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 6));
        h.instructions.add(new InsnNode(Opcodes.ICONST_0));
        h.instructions.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Object"));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/reflect/Method", "invoke", "(Ljava/lang/Object;[Ljava/lang/Object;)Ljava/lang/Object;", false));
        h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 7));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 7));
        h.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lNext));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        h.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$getSpellId", "Ljava/lang/reflect/Method;"));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 7));
        h.instructions.add(new InsnNode(Opcodes.ICONST_0));
        h.instructions.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Object"));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/reflect/Method", "invoke", "(Ljava/lang/Object;[Ljava/lang/Object;)Ljava/lang/Object;", false));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "equals", "(Ljava/lang/Object;)Z", false));
        h.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lNext));
        h.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$qcCtor", "Ljava/lang/reflect/Constructor;"));
        h.instructions.add(new InsnNode(Opcodes.ICONST_1));
        h.instructions.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Object"));
        h.instructions.add(new InsnNode(Opcodes.DUP));
        h.instructions.add(new InsnNode(Opcodes.ICONST_0));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 5));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Integer", "valueOf", "(I)Ljava/lang/Integer;", false));
        h.instructions.add(new InsnNode(Opcodes.AASTORE));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/reflect/Constructor", "newInstance", "([Ljava/lang/Object;)Ljava/lang/Object;", false));
        h.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/network/protocol/common/custom/CustomPacketPayload"));
        h.instructions.add(new InsnNode(Opcodes.ICONST_0));
        h.instructions.add(new TypeInsnNode(Opcodes.ANEWARRAY, "net/minecraft/network/protocol/common/custom/CustomPacketPayload"));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/neoforged/neoforge/client/network/ClientPacketDistributor",
            "sendToServer", "(Lnet/minecraft/network/protocol/common/custom/CustomPacketPayload;[Lnet/minecraft/network/protocol/common/custom/CustomPacketPayload;)V", false));
        h.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "java/lang/Boolean", "TRUE", "Ljava/lang/Boolean;"));
        h.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "available", "Ljava/lang/Boolean;"));
        h.instructions.add(new InsnNode(Opcodes.ICONST_1));
        h.instructions.add(new InsnNode(Opcodes.IRETURN));
        h.instructions.add(lNext);
        if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_FULL, 6,
            new Object[]{"net/minecraft/resources/Identifier", "net/minecraft/client/player/LocalPlayer",
                "java/lang/Object", Opcodes.INTEGER, "java/lang/String", Opcodes.INTEGER}, 0, new Object[]{}));
        h.instructions.add(new IincInsnNode(5, 1));
        h.instructions.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
        h.instructions.add(lEndLoop);
        if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        h.instructions.add(lTryEnd);
        h.instructions.add(new InsnNode(Opcodes.ICONST_0));
        h.instructions.add(new InsnNode(Opcodes.IRETURN));
        h.instructions.add(lCatch);
        if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_FULL, 1,
            new Object[]{"net/minecraft/resources/Identifier"}, 1, new Object[]{"java/lang/Throwable"}));
        h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
        h.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "available", "Ljava/lang/Boolean;"));
        LabelNode lSkipWarn = new LabelNode();
        h.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, lSkipWarn));
        h.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "com/niko/voicespells/VoiceSpells", "LOGGER", "Lorg/slf4j/Logger;"));
        h.instructions.add(new LdcInsnNode("Iron's Spells client cast path unavailable ({}); falling back to the server-side cast for the rest of this session"));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Throwable", "toString", "()Ljava/lang/String;", false));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "org/slf4j/Logger", "warn", "(Ljava/lang/String;Ljava/lang/Object;)V", true));
        h.instructions.add(lSkipWarn);
        if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        h.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "java/lang/Boolean", "FALSE", "Ljava/lang/Boolean;"));
        h.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "available", "Ljava/lang/Boolean;"));
        h.instructions.add(new InsnNode(Opcodes.ICONST_0));
        h.instructions.add(new InsnNode(Opcodes.IRETURN));
        h.maxStack = 6;
        h.maxLocals = 8;
        cn.methods.add(h);
        st.notes.add("VoiceSpells ClientCast.tryCast: cached 4 Class.forName + 6 reflective lookups");
        return true;
    }

    // -------------------------------------------------------------------------
    // 3. Malum-Suite-26.4.jar
    // -------------------------------------------------------------------------

    private static boolean patchMalumSpiritRepairRecipe(ClassNode cn, boolean emitFrames, Stats st) {
        MethodNode mn = findMethod(cn, "matches", "(Lcom/sammy/malum/core/systems/recipe/SpiritBasedRecipeInput;Lnet/minecraft/world/item/ItemStack;)Z");
        if (mn == null || hasMethod(cn, "oalgo$anyValidItem")) return false;
        AbstractInsnNode stCall = null, anyMatch = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m && "java/util/List".equals(m.owner) && "stream".equals(m.name)) stCall = m;
            else if (stCall != null && n instanceof MethodInsnNode m && "java/util/stream/Stream".equals(m.owner) && "anyMatch".equals(m.name)) {
                anyMatch = m;
                break;
            }
        }
        if (stCall == null || anyMatch == null) return false;
        AbstractInsnNode cur = stCall;
        while (cur != anyMatch) {
            AbstractInsnNode nxt = cur.getNext();
            mn.instructions.remove(cur);
            cur = nxt;
        }
        mn.instructions.insertBefore(anyMatch, new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.set(anyMatch, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$anyValidItem",
            "(Ljava/util/List;Lnet/minecraft/world/item/ItemStack;)Z", false));

        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$anyValidItem", "(Ljava/util/List;Lnet/minecraft/world/item/ItemStack;)Z", null, null);
        LabelNode lLoop = new LabelNode(), lDone = new LabelNode(), lNext = new LabelNode();
        h.instructions.add(new InsnNode(Opcodes.ICONST_0));
        h.instructions.add(new VarInsnNode(Opcodes.ISTORE, 2));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        h.instructions.add(new VarInsnNode(Opcodes.ISTORE, 3));
        h.instructions.add(lLoop);
        if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_APPEND, 2, new Object[]{Opcodes.INTEGER, Opcodes.INTEGER}, 0, null));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3));
        h.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        h.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/core/Holder"));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "is", "(Lnet/minecraft/core/Holder;)Z", false));
        h.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lNext));
        h.instructions.add(new InsnNode(Opcodes.ICONST_1));
        h.instructions.add(new InsnNode(Opcodes.IRETURN));
        h.instructions.add(lNext);
        if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        h.instructions.add(new IincInsnNode(2, 1));
        h.instructions.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
        h.instructions.add(lDone);
        if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        h.instructions.add(new InsnNode(Opcodes.ICONST_0));
        h.instructions.add(new InsnNode(Opcodes.IRETURN));
        h.maxStack = 3;
        h.maxLocals = 4;
        cn.methods.add(h);
        st.notes.add("SpiritRepairRecipe.matches: List.stream().anyMatch() -> zero-alloc loop");
        return true;
    }

    private static boolean patchLodestoneRecipeType(ClassNode cn, boolean emitFrames, Stats st) {
        MethodNode mn = findMethod(cn, "getRecipes", "(Lnet/minecraft/world/level/Level;Lnet/minecraft/world/item/crafting/RecipeType;)Ljava/util/List;");
        if (mn == null || hasMethod(cn, "oalgo$unwrapHolders")) return false;
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) mn.localVariables.clear();
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "getRecipeHolders",
            "(Lnet/minecraft/world/level/Level;Lnet/minecraft/world/item/crafting/RecipeType;)Ljava/util/List;", false));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$unwrapHolders",
            "(Ljava/util/List;)Ljava/util/List;", false));
        mn.instructions.add(new InsnNode(Opcodes.ARETURN));

        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$unwrapHolders", "(Ljava/util/List;)Ljava/util/List;", null, null);
        LabelNode lLoop = new LabelNode(), lDone = new LabelNode();
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        h.instructions.add(new VarInsnNode(Opcodes.ISTORE, 1));
        h.instructions.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        h.instructions.add(new InsnNode(Opcodes.DUP));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "(I)V", false));
        h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
        h.instructions.add(new InsnNode(Opcodes.ICONST_0));
        h.instructions.add(new VarInsnNode(Opcodes.ISTORE, 3));
        h.instructions.add(lLoop);
        if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_APPEND, 3, new Object[]{Opcodes.INTEGER, "java/util/ArrayList", Opcodes.INTEGER}, 0, null));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
        h.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        h.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/item/crafting/RecipeHolder"));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/crafting/RecipeHolder", "value", "()Lnet/minecraft/world/item/crafting/Recipe;", false));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
        h.instructions.add(new InsnNode(Opcodes.POP));
        h.instructions.add(new IincInsnNode(3, 1));
        h.instructions.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
        h.instructions.add(lDone);
        if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        h.instructions.add(new InsnNode(Opcodes.ARETURN));
        h.maxStack = 3;
        h.maxLocals = 4;
        cn.methods.add(h);
        st.notes.add("LodestoneRecipeType.getRecipes: stream().map().collect() -> pre-sized ArrayList loop");
        return true;
    }

    // -------------------------------------------------------------------------
    // 4. Occultism-Suite-26.4.jar & 7. goety-3.2.3.jar shared O(1) lookup
    // -------------------------------------------------------------------------

    private static boolean patchGlobalPlayerLookup(ClassNode cn, String mName, boolean emitFrames, Stats st) {
        MethodNode mn = findMethod(cn, mName, "(Ljava/util/UUID;)Ljava/util/Optional;");
        if (mn == null || hasMethod(cn, "oalgo$fastPlayerLookup")) return false;
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) mn.localVariables.clear();
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$fastPlayerLookup", "(Ljava/util/UUID;)Ljava/util/Optional;", false));
        mn.instructions.add(new InsnNode(Opcodes.ARETURN));

        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$fastPlayerLookup", "(Ljava/util/UUID;)Ljava/util/Optional;", null, null);
        LabelNode lNonNull = new LabelNode();
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/neoforged/neoforge/server/ServerLifecycleHooks",
            "getCurrentServer", "()Lnet/minecraft/server/MinecraftServer;", false));
        h.instructions.add(new InsnNode(Opcodes.DUP));
        h.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, lNonNull));
        h.instructions.add(new InsnNode(Opcodes.POP));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Optional", "empty", "()Ljava/util/Optional;", false));
        h.instructions.add(new InsnNode(Opcodes.ARETURN));
        h.instructions.add(lNonNull);
        if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_SAME1, 0, null, 1, new Object[]{"net/minecraft/server/MinecraftServer"}));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/MinecraftServer",
            "getPlayerList", "()Lnet/minecraft/server/players/PlayerList;", false));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/players/PlayerList",
            "getPlayer", "(Ljava/util/UUID;)Lnet/minecraft/server/level/ServerPlayer;", false));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Optional", "ofNullable",
            "(Ljava/lang/Object;)Ljava/util/Optional;", false));
        h.instructions.add(new InsnNode(Opcodes.ARETURN));
        h.maxStack = 2;
        h.maxLocals = 1;
        cn.methods.add(h);
        st.notes.add(cn.name + "." + mName + ": O(42 dims) scan + NPE -> O(1) null-safe PlayerList.getPlayer");
        return true;
    }

    private static boolean patchOccultismFamiliarRing(ClassNode cn, boolean emitFrames, Stats st) {
        MethodNode mn = findMethod(cn, "handleFamiliarTypeTag", "(Lnet/minecraft/world/item/ItemStack;)V");
        if (mn == null || hasMethod(cn, "oalgo$safeCreate")) return false;
        boolean changed = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "net/minecraft/world/entity/EntityType".equals(mi.owner)
                && "create".equals(mi.name)
                && "(Lnet/minecraft/world/level/Level;Lnet/minecraft/world/entity/EntitySpawnReason;)Lnet/minecraft/world/entity/Entity;".equals(mi.desc)) {
                mn.instructions.set(mi, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$safeCreate",
                    "(Lnet/minecraft/world/entity/EntityType;Lnet/minecraft/world/level/Level;Lnet/minecraft/world/entity/EntitySpawnReason;)Lnet/minecraft/world/entity/Entity;", false));
                changed = true;
            }
        }
        if (changed && !hasMethod(cn, "oalgo$safeCreate")) {
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                "oalgo$safeCreate", "(Lnet/minecraft/world/entity/EntityType;Lnet/minecraft/world/level/Level;Lnet/minecraft/world/entity/EntitySpawnReason;)Lnet/minecraft/world/entity/Entity;", null, null);
            LabelNode lOk = new LabelNode();
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            h.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, lOk));
            h.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
            h.instructions.add(new InsnNode(Opcodes.ARETURN));
            h.instructions.add(lOk);
            if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/EntityType",
                "create", "(Lnet/minecraft/world/level/Level;Lnet/minecraft/world/entity/EntitySpawnReason;)Lnet/minecraft/world/entity/Entity;", false));
            h.instructions.add(new InsnNode(Opcodes.ARETURN));
            h.maxStack = 3;
            h.maxLocals = 3;
            cn.methods.add(h);
            st.notes.add("FamiliarRingItem.handleFamiliarTypeTag: null-guarded ServerLevel before EntityType.create");
        }
        return changed;
    }

    private static boolean patchOccultismSpiritFire(ClassNode cn, boolean emitFrames, Stats st) {
        MethodNode mn = findMethod(cn, "entityInside",
            "(Lnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/entity/Entity;Lnet/minecraft/world/entity/InsideBlockEffectApplier;Z)V");
        if (mn == null || hasMethod(cn, "oalgo$skipItem")) return false;
        // Fast-exit before `new SingleRecipeInput(...)` if itemEntity.isRemoved() || itemEntity.getItem().isEmpty()
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && "net/minecraft/world/item/crafting/SingleRecipeInput".equals(ti.desc)) {
                // Find the return label right at the end of the method
                AbstractInsnNode last = mn.instructions.getLast();
                while (last != null && last.getOpcode() != Opcodes.RETURN) last = last.getPrevious();
                if (last == null) return false;
                LabelNode lRet = new LabelNode();
                mn.instructions.insertBefore(last, lRet);
                // Careful: local 8 is ItemEntity. Never jump to a brand new label without matching frame -> instead wrap via helper!
                mn.instructions.remove(lRet);
                break;
            }
        }
        // Zero-frame-change approach: replace getRecipeFor inside entityInside with oalgo$fastGetRecipe(rm, rt, input, level, itemEntity)
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "net/minecraft/world/item/crafting/RecipeManager".equals(mi.owner)
                && "getRecipeFor".equals(mi.name)) {
                mn.instructions.insertBefore(mi, new VarInsnNode(Opcodes.ALOAD, 8));
                mn.instructions.set(mi, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$fastGetRecipe",
                    "(Lnet/minecraft/world/item/crafting/RecipeManager;Lnet/minecraft/world/item/crafting/RecipeType;Lnet/minecraft/world/item/crafting/RecipeInput;Lnet/minecraft/world/level/Level;Lnet/minecraft/world/entity/item/ItemEntity;)Ljava/util/Optional;", false));

                MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                    "oalgo$fastGetRecipe",
                    "(Lnet/minecraft/world/item/crafting/RecipeManager;Lnet/minecraft/world/item/crafting/RecipeType;Lnet/minecraft/world/item/crafting/RecipeInput;Lnet/minecraft/world/level/Level;Lnet/minecraft/world/entity/item/ItemEntity;)Ljava/util/Optional;", null, null);
                LabelNode lDo = new LabelNode(), lSkip = new LabelNode();
                h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
                h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/item/ItemEntity", "isRemoved", "()Z", false));
                h.instructions.add(new JumpInsnNode(Opcodes.IFNE, lSkip));
                h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
                h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/item/ItemEntity", "getItem", "()Lnet/minecraft/world/item/ItemStack;", false));
                h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "isEmpty", "()Z", false));
                h.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lDo));
                h.instructions.add(lSkip);
                if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
                h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Optional", "empty", "()Ljava/util/Optional;", false));
                h.instructions.add(new InsnNode(Opcodes.ARETURN));
                h.instructions.add(lDo);
                if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
                h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
                h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
                h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/crafting/RecipeManager",
                    "getRecipeFor", "(Lnet/minecraft/world/item/crafting/RecipeType;Lnet/minecraft/world/item/crafting/RecipeInput;Lnet/minecraft/world/level/Level;)Ljava/util/Optional;", false));
                h.instructions.add(new InsnNode(Opcodes.ARETURN));
                h.maxStack = 4;
                h.maxLocals = 5;
                cn.methods.add(h);
                st.notes.add("SpiritFireBlock.entityInside: skip RecipeManager.getRecipeFor for removed/empty items");
                return true;
            }
        }
        return false;
    }

    // -------------------------------------------------------------------------
    // 5. ForbiddenArcanus-Suite-26.4.jar
    // -------------------------------------------------------------------------

    private static boolean patchCombineAurealTankRecipe(ClassNode cn, boolean emitFrames, Stats st) {
        MethodNode mn = findMethod(cn, "matches", "(Lnet/minecraft/world/item/crafting/CraftingInput;Lnet/minecraft/world/level/Level;)Z");
        if (mn == null || hasMethod(cn, "oalgo$hasAtLeastTwoNonEmpty")) return false;
        AbstractInsnNode stCall = null, sizeCall = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m && "java/util/List".equals(m.owner) && "stream".equals(m.name)) stCall = m;
            else if (stCall != null && n instanceof MethodInsnNode m && "java/util/List".equals(m.owner) && "size".equals(m.name)) {
                sizeCall = m;
                break;
            }
        }
        if (stCall == null || sizeCall == null) return false;
        // Replace `items.stream().filter(...).toList().size() > 1` with `oalgo$countUpToTwo(items) > 1`
        AbstractInsnNode cur = stCall;
        while (cur != sizeCall) {
            AbstractInsnNode nxt = cur.getNext();
            mn.instructions.remove(cur);
            cur = nxt;
        }
        mn.instructions.set(sizeCall, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name,
            "oalgo$hasAtLeastTwoNonEmpty", "(Ljava/util/List;)I", false));

        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$hasAtLeastTwoNonEmpty", "(Ljava/util/List;)I", null, null);
        LabelNode lLoop = new LabelNode(), lDone = new LabelNode(), lNext = new LabelNode();
        h.instructions.add(new InsnNode(Opcodes.ICONST_0));
        h.instructions.add(new VarInsnNode(Opcodes.ISTORE, 1)); // count
        h.instructions.add(new InsnNode(Opcodes.ICONST_0));
        h.instructions.add(new VarInsnNode(Opcodes.ISTORE, 2)); // i
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        h.instructions.add(new VarInsnNode(Opcodes.ISTORE, 3)); // n
        h.instructions.add(lLoop);
        if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_APPEND, 3, new Object[]{Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER}, 0, null));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3));
        h.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        h.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/item/ItemStack"));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "isEmpty", "()Z", false));
        h.instructions.add(new JumpInsnNode(Opcodes.IFNE, lNext));
        h.instructions.add(new IincInsnNode(1, 1));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
        h.instructions.add(new InsnNode(Opcodes.ICONST_2));
        h.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));
        h.instructions.add(lNext);
        if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        h.instructions.add(new IincInsnNode(2, 1));
        h.instructions.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
        h.instructions.add(lDone);
        if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
        h.instructions.add(new InsnNode(Opcodes.IRETURN));
        h.maxStack = 2;
        h.maxLocals = 4;
        cn.methods.add(h);
        st.notes.add("CombineAurealTankRecipe.matches: stream().filter().toList().size() -> early-exit loop");
        return true;
    }

    // -------------------------------------------------------------------------
    // 6. NaturesAura-Suite-26.4.jar
    // -------------------------------------------------------------------------

    private static boolean patchPotionGeneratorMethodHandle(ClassNode cn, boolean emitFrames, Stats st) {
        MethodNode mn = findMethod(cn, "tick", "()V");
        if (mn == null || hasField(cn, "oalgo$mhPotion")) return false;
        boolean changed = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "java/lang/reflect/Field".equals(mi.owner)
                && "get".equals(mi.name) && "(Ljava/lang/Object;)Ljava/lang/Object;".equals(mi.desc)) {
                AbstractInsnNode prevField = prevReal(prevReal(mi));
                if (prevField instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETSTATIC && "POTION_CONTENTS_FIELD".equals(fi.name)) {
                    mn.instructions.remove(prevField);
                    mn.instructions.set(mi, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$getPotionContents",
                        "(Ljava/lang/Object;)Ljava/lang/Object;", false));
                    changed = true;
                    break;
                }
            }
        }
        if (!changed) return false;
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE | Opcodes.ACC_SYNTHETIC,
            "oalgo$mhPotion", "Ljava/lang/invoke/MethodHandle;", null, null));
        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$getPotionContents", "(Ljava/lang/Object;)Ljava/lang/Object;", null, new String[]{"java/lang/IllegalAccessException"});
        LabelNode lTry = new LabelNode(), lEnd = new LabelNode(), lCatch = new LabelNode(), lHave = new LabelNode();
        h.tryCatchBlocks.add(new TryCatchBlockNode(lTry, lEnd, lCatch, "java/lang/Throwable"));
        h.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$mhPotion", "Ljava/lang/invoke/MethodHandle;"));
        h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, lHave));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/invoke/MethodHandles", "lookup", "()Ljava/lang/invoke/MethodHandles$Lookup;", false));
        h.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "POTION_CONTENTS_FIELD", "Ljava/lang/reflect/Field;"));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/invoke/MethodHandles$Lookup", "unreflectGetter",
            "(Ljava/lang/reflect/Field;)Ljava/lang/invoke/MethodHandle;", false));
        h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "oalgo$mhPotion", "Ljava/lang/invoke/MethodHandle;"));
        h.instructions.add(lHave);
        if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_APPEND, 1, new Object[]{"java/lang/invoke/MethodHandle"}, 0, null));
        h.instructions.add(lTry);
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/invoke/MethodHandle", "invoke", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        h.instructions.add(lEnd);
        h.instructions.add(new InsnNode(Opcodes.ARETURN));
        h.instructions.add(lCatch);
        if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_SAME1, 0, null, 1, new Object[]{"java/lang/Throwable"}));
        h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
        h.instructions.add(new TypeInsnNode(Opcodes.NEW, "java/lang/IllegalAccessException"));
        h.instructions.add(new InsnNode(Opcodes.DUP));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Throwable", "toString", "()Ljava/lang/String;", false));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/IllegalAccessException", "<init>", "(Ljava/lang/String;)V", false));
        h.instructions.add(new InsnNode(Opcodes.ATHROW));
        h.maxStack = 3;
        h.maxLocals = 3;
        cn.methods.add(h);
        st.notes.add("BlockEntityPotionGenerator.tick: Field.get reflection -> cached MethodHandle getter");
        return true;
    }

    // -------------------------------------------------------------------------
    // 7. goety-3.2.3.jar
    // -------------------------------------------------------------------------

    private static boolean patchGoetyInfuserEmptyCheck(ClassNode cn, boolean emitFrames, Stats st) {
        MethodNode mn = findMethod(cn, "getRecipes", "(Lnet/minecraft/world/item/ItemStack;)Ljava/util/Optional;");
        if (mn == null || hasMethod(cn, "oalgo$allEmpty")) return false;
        AbstractInsnNode stCall = null, noneMatch = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m && "net/minecraft/core/NonNullList".equals(m.owner) && "stream".equals(m.name)) stCall = m;
            else if (stCall != null && n instanceof MethodInsnNode m && "java/util/stream/Stream".equals(m.owner) && "noneMatch".equals(m.name)) {
                noneMatch = m;
                break;
            }
        }
        if (stCall == null || noneMatch == null) return false;
        AbstractInsnNode indy = prevReal(noneMatch);
        if (!(indy instanceof InvokeDynamicInsnNode)) return false;
        // Call the exact lambda method directly inside our zero-alloc loop!
        // Verify bsmArgs[1] is a Handle pointing to a static (ItemStack)Z method in cn.name
        InvokeDynamicInsnNode idn = (InvokeDynamicInsnNode) indy;
        if (idn.bsmArgs.length < 2 || !(idn.bsmArgs[1] instanceof Handle bh)) {
            return false;
        }
        boolean isStaticStackPred = bh.getTag() == Opcodes.H_INVOKESTATIC && bh.getDesc().equals("(Lnet/minecraft/world/item/ItemStack;)Z");
        boolean isVirtStackPred = bh.getTag() == Opcodes.H_INVOKEVIRTUAL && "net/minecraft/world/item/ItemStack".equals(bh.getOwner()) && bh.getDesc().equals("()Z");
        if (!isStaticStackPred && !isVirtStackPred) {
            return false;
        }
        AbstractInsnNode cur = stCall;
        while (cur != noneMatch) {
            AbstractInsnNode nxt = cur.getNext();
            mn.instructions.remove(cur);
            cur = nxt;
        }
        mn.instructions.set(noneMatch, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$allEmpty",
            "(Lnet/minecraft/core/NonNullList;)Z", false));

        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$allEmpty", "(Lnet/minecraft/core/NonNullList;)Z", null, null);
        LabelNode lLoop = new LabelNode(), lDone = new LabelNode();
        h.instructions.add(new InsnNode(Opcodes.ICONST_0));
        h.instructions.add(new VarInsnNode(Opcodes.ISTORE, 1));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/NonNullList", "size", "()I", false));
        h.instructions.add(new VarInsnNode(Opcodes.ISTORE, 2));
        h.instructions.add(lLoop);
        if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_APPEND, 2, new Object[]{Opcodes.INTEGER, Opcodes.INTEGER}, 0, null));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
        h.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/NonNullList", "get", "(I)Ljava/lang/Object;", false));
        h.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/item/ItemStack"));
        if (isStaticStackPred) {
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, bh.getOwner(), bh.getName(), bh.getDesc(), false));
        } else {
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, bh.getOwner(), bh.getName(), bh.getDesc(), false));
        }
        LabelNode lNext = new LabelNode();
        h.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lNext));
        h.instructions.add(new InsnNode(Opcodes.ICONST_0));
        h.instructions.add(new InsnNode(Opcodes.IRETURN));
        h.instructions.add(lNext);
        if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        h.instructions.add(new IincInsnNode(1, 1));
        h.instructions.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
        h.instructions.add(lDone);
        if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        h.instructions.add(new InsnNode(Opcodes.ICONST_1));
        h.instructions.add(new InsnNode(Opcodes.IRETURN));
        h.maxStack = 2;
        h.maxLocals = 3;
        cn.methods.add(h);
        st.notes.add(cn.name + ".getRecipes: NonNullList.stream().noneMatch() -> zero-alloc loop");
        return true;
    }

    private static boolean patchGoetyWarlockGarment(ClassNode cn, boolean emitFrames, Stats st) {
        MethodNode mn = findMethod(cn, "inventoryTick",
            "(Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/world/entity/Entity;Lnet/minecraft/world/entity/EquipmentSlot;)V");
        if (mn == null || hasMethod(cn, "oalgo$findHarmfulEffect")) return false;
        AbstractInsnNode stCall = null, findFirst = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m && "java/util/Collection".equals(m.owner) && "stream".equals(m.name)) stCall = m;
            else if (stCall != null && n instanceof MethodInsnNode m && "java/util/stream/Stream".equals(m.owner) && "findFirst".equals(m.name)) {
                findFirst = m;
                break;
            }
        }
        if (stCall == null || findFirst == null) return false;
        if (findMethod(cn, "lambda$inventoryTick$0", "(Lnet/minecraft/world/effect/MobEffectInstance;)Z") == null) return false;
        AbstractInsnNode cur = stCall;
        while (cur != findFirst) {
            AbstractInsnNode nxt = cur.getNext();
            mn.instructions.remove(cur);
            cur = nxt;
        }
        mn.instructions.set(findFirst, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$findHarmfulEffect",
            "(Ljava/util/Collection;)Ljava/util/Optional;", false));

        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$findHarmfulEffect", "(Ljava/util/Collection;)Ljava/util/Optional;", null, null);
        LabelNode lLoop = new LabelNode(), lDone = new LabelNode(), lNext = new LabelNode();
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "isEmpty", "()Z", true));
        h.instructions.add(new JumpInsnNode(Opcodes.IFNE, lDone));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "iterator", "()Ljava/util/Iterator;", true));
        h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
        h.instructions.add(lLoop);
        if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_APPEND, 1, new Object[]{"java/util/Iterator"}, 0, null));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        h.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lDone));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        h.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/effect/MobEffectInstance"));
        h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "lambda$inventoryTick$0",
            "(Lnet/minecraft/world/effect/MobEffectInstance;)Z", false));
        h.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lNext));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Optional", "of", "(Ljava/lang/Object;)Ljava/util/Optional;", false));
        h.instructions.add(new InsnNode(Opcodes.ARETURN));
        h.instructions.add(lNext);
        if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        h.instructions.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
        h.instructions.add(lDone);
        if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{"java/util/Collection"}, 0, new Object[]{}));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Optional", "empty", "()Ljava/util/Optional;", false));
        h.instructions.add(new InsnNode(Opcodes.ARETURN));
        h.maxStack = 2;
        h.maxLocals = 3;
        cn.methods.add(h);
        st.notes.add("WarlockGarmentItem.inventoryTick: getActiveEffects().stream().filter().findFirst() -> zero-alloc loop");
        return true;
    }

    // -------------------------------------------------------------------------
    // 8. hexerei-26.4.jar
    // -------------------------------------------------------------------------

    private static boolean patchHexereiOwlCanTeleport(ClassNode cn, boolean emitFrames, Stats st) {
        MethodNode mn = findMethod(cn, "canTeleportTo", "(Lnet/minecraft/resources/ResourceKey;Lnet/minecraft/core/BlockPos;)Z");
        if (mn == null || hasMethod(cn, "oalgo$canTeleportTo")) return false;
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) mn.localVariables.clear();
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "oalgo$canTeleportTo",
            "(Lnet/minecraft/resources/ResourceKey;Lnet/minecraft/core/BlockPos;)Z", false));
        mn.instructions.add(new InsnNode(Opcodes.IRETURN));

        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC, "oalgo$canTeleportTo",
            "(Lnet/minecraft/resources/ResourceKey;Lnet/minecraft/core/BlockPos;)Z", null, null);
        LabelNode lFalse = new LabelNode();
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getY", "()I", false));
        h.instructions.add(new IntInsnNode(Opcodes.BIPUSH, -64));
        h.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPLE, lFalse));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "level", "()Lnet/minecraft/world/level/Level;", false));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "getServer", "()Lnet/minecraft/server/MinecraftServer;", false));
        h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        h.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lFalse));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/MinecraftServer", "getLevel",
            "(Lnet/minecraft/resources/ResourceKey;)Lnet/minecraft/server/level/ServerLevel;", false));
        h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 4));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        h.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lFalse));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel", "getFluidState",
            "(Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/material/FluidState;", false));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/material/FluidState", "isEmpty", "()Z", false));
        h.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lFalse));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "blockPosition", "()Lnet/minecraft/core/BlockPos;", false));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "subtract",
            "(Lnet/minecraft/core/Vec3i;)Lnet/minecraft/core/BlockPos;", false));
        h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 5));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "getBoundingBox", "()Lnet/minecraft/world/phys/AABB;", false));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/phys/AABB", "move",
            "(Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/phys/AABB;", false));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel", "noCollision",
            "(Lnet/minecraft/world/entity/Entity;Lnet/minecraft/world/phys/AABB;)Z", false));
        h.instructions.add(new InsnNode(Opcodes.IRETURN));
        h.instructions.add(lFalse);
        if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_FULL, 3,
            new Object[]{cn.name, "net/minecraft/resources/ResourceKey", "net/minecraft/core/BlockPos"}, 0, new Object[]{}));
        h.instructions.add(new InsnNode(Opcodes.ICONST_0));
        h.instructions.add(new InsnNode(Opcodes.IRETURN));
        h.maxStack = 4;
        h.maxLocals = 6;
        cn.methods.add(h);
        st.notes.add("OwlEntity.canTeleportTo: null-safe server + 3x getLevel -> 1x + fluid early-out");
        return true;
    }

    private static boolean patchHexereiSafeOwnerServerPlayerCast(ClassNode cn, boolean emitFrames, Stats st) {
        MethodNode mn = findMethod(cn, "canUse", "()Z");
        if (mn == null || hasMethod(cn, "oalgo$asServerPlayer")) return false;
        boolean changed = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.CHECKCAST
                && "net/minecraft/server/level/ServerPlayer".equals(ti.desc)) {
                mn.instructions.set(ti, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$asServerPlayer",
                    "(Lnet/minecraft/world/entity/LivingEntity;)Lnet/minecraft/server/level/ServerPlayer;", false));
                changed = true;
                break;
            }
        }
        if (changed) {
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                "oalgo$asServerPlayer", "(Lnet/minecraft/world/entity/LivingEntity;)Lnet/minecraft/server/level/ServerPlayer;", null, null);
            LabelNode lOk = new LabelNode();
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/server/level/ServerPlayer"));
            h.instructions.add(new JumpInsnNode(Opcodes.IFNE, lOk));
            h.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
            h.instructions.add(new InsnNode(Opcodes.ARETURN));
            h.instructions.add(lOk);
            if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/server/level/ServerPlayer"));
            h.instructions.add(new InsnNode(Opcodes.ARETURN));
            h.maxStack = 1;
            h.maxLocals = 1;
            cn.methods.add(h);
            st.notes.add(cn.name + ".canUse: guarded ServerPlayer cast (prevents CCE)");
        }
        return changed;
    }

    private static boolean patchHexereiDipperRecipe(ClassNode cn, boolean emitFrames, Stats st) {
        MethodNode mn = findMethod(cn, "matches", "(Lnet/minecraft/world/item/crafting/CraftingInput;Lnet/minecraft/world/level/Level;)Z");
        if (mn == null || hasMethod(cn, "oalgo$anyMatchInput")) return false;
        if (findMethod(cn, "lambda$matches$0", "(Lnet/minecraft/world/item/ItemStack;)Z") == null) return false;
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) mn.localVariables.clear();
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/crafting/CraftingInput", "items", "()Ljava/util/List;", false));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name, "oalgo$anyMatchInput", "(Ljava/util/List;)Z", false));
        mn.instructions.add(new InsnNode(Opcodes.IRETURN));

        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC, "oalgo$anyMatchInput", "(Ljava/util/List;)Z", null, null);
        LabelNode lLoop = new LabelNode(), lDone = new LabelNode(), lNext = new LabelNode();
        h.instructions.add(new InsnNode(Opcodes.ICONST_0));
        h.instructions.add(new VarInsnNode(Opcodes.ISTORE, 2));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        h.instructions.add(new VarInsnNode(Opcodes.ISTORE, 3));
        h.instructions.add(lLoop);
        if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_APPEND, 2, new Object[]{Opcodes.INTEGER, Opcodes.INTEGER}, 0, null));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3));
        h.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        h.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/item/ItemStack"));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name, "lambda$matches$0", "(Lnet/minecraft/world/item/ItemStack;)Z", false));
        h.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lNext));
        h.instructions.add(new InsnNode(Opcodes.ICONST_1));
        h.instructions.add(new InsnNode(Opcodes.IRETURN));
        h.instructions.add(lNext);
        if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        h.instructions.add(new IincInsnNode(2, 1));
        h.instructions.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
        h.instructions.add(lDone);
        if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        h.instructions.add(new InsnNode(Opcodes.ICONST_0));
        h.instructions.add(new InsnNode(Opcodes.IRETURN));
        h.maxStack = 3;
        h.maxLocals = 4;
        cn.methods.add(h);
        st.notes.add("DipperRecipe.matches: List.stream().anyMatch() -> zero-alloc loop");
        return true;
    }

    private static boolean patchHexereiDryingRackRecipe(ClassNode cn, boolean emitFrames, Stats st) {
        MethodNode mn = findMethod(cn, "matches", "(Lnet/minecraft/world/item/crafting/CraftingInput;Lnet/minecraft/world/level/Level;)Z");
        if (mn == null || hasMethod(cn, "oalgo$anyMatchInput")) return false;
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) mn.localVariables.clear();
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "input", "Lnet/minecraft/world/item/crafting/Ingredient;"));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/crafting/CraftingInput", "items", "()Ljava/util/List;", false));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$anyMatchInput",
            "(Lnet/minecraft/world/item/crafting/Ingredient;Ljava/util/List;)Z", false));
        mn.instructions.add(new InsnNode(Opcodes.IRETURN));

        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$anyMatchInput", "(Lnet/minecraft/world/item/crafting/Ingredient;Ljava/util/List;)Z", null, null);
        LabelNode lLoop = new LabelNode(), lDone = new LabelNode(), lNext = new LabelNode();
        h.instructions.add(new InsnNode(Opcodes.ICONST_0));
        h.instructions.add(new VarInsnNode(Opcodes.ISTORE, 2));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        h.instructions.add(new VarInsnNode(Opcodes.ISTORE, 3));
        h.instructions.add(lLoop);
        if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_APPEND, 2, new Object[]{Opcodes.INTEGER, Opcodes.INTEGER}, 0, null));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3));
        h.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        h.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/item/ItemStack"));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/crafting/Ingredient", "test", "(Lnet/minecraft/world/item/ItemStack;)Z", false));
        h.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lNext));
        h.instructions.add(new InsnNode(Opcodes.ICONST_1));
        h.instructions.add(new InsnNode(Opcodes.IRETURN));
        h.instructions.add(lNext);
        if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        h.instructions.add(new IincInsnNode(2, 1));
        h.instructions.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
        h.instructions.add(lDone);
        if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        h.instructions.add(new InsnNode(Opcodes.ICONST_0));
        h.instructions.add(new InsnNode(Opcodes.IRETURN));
        h.maxStack = 3;
        h.maxLocals = 4;
        cn.methods.add(h);
        st.notes.add("DryingRackRecipe.matches: List.stream().anyMatch() -> zero-alloc loop");
        return true;
    }

    // -------------------------------------------------------------------------
    // 9. eidolon_repraised-26.4.jar
    // -------------------------------------------------------------------------

    private static boolean patchEidolonRitualGoalFilter(ClassNode cn, boolean emitFrames, Stats st) {
        MethodNode mn = findMethod(cn, "tick", "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;)Lalexthw/eidolon_repraised/api/ritual/Ritual$RitualResult;");
        if (mn == null || hasMethod(cn, "oalgo$filterGoals")) return false;
        AbstractInsnNode stCall = null, endCall = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m && "java/util/Set".equals(m.owner) && "stream".equals(m.name)) stCall = m;
            else if (stCall != null && n instanceof MethodInsnNode m && "java/util/stream/Stream".equals(m.owner)
                && ("toList".equals(m.name) || "collect".equals(m.name))) {
                endCall = m;
                break;
            }
        }
        if (stCall == null || endCall == null) return false;
        AbstractInsnNode cur = stCall;
        while (cur != endCall) {
            AbstractInsnNode nxt = cur.getNext();
            mn.instructions.remove(cur);
            cur = nxt;
        }
        mn.instructions.set(endCall, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$filterGoals",
            "(Ljava/util/Set;)Ljava/util/List;", false));

        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$filterGoals", "(Ljava/util/Set;)Ljava/util/List;", null, null);
        LabelNode lLoop = new LabelNode(), lDone = new LabelNode(), lNext = new LabelNode();
        h.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
        h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1)); // lazy ArrayList
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "iterator", "()Ljava/util/Iterator;", true));
        h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
        h.instructions.add(lLoop);
        if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_APPEND, 2, new Object[]{"java/util/ArrayList", "java/util/Iterator"}, 0, null));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        h.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lDone));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        h.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/entity/ai/goal/WrappedGoal"));
        h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/ai/goal/WrappedGoal", "isRunning", "()Z", false));
        h.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lNext));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/ai/goal/WrappedGoal", "getGoal", "()Lnet/minecraft/world/entity/ai/goal/Goal;", false));
        h.instructions.add(new TypeInsnNode(Opcodes.INSTANCEOF, "alexthw/eidolon_repraised/common/entity/ai/GoToPositionGoal"));
        h.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lNext));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        LabelNode lOk = new LabelNode();
        h.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, lOk));
        h.instructions.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        h.instructions.add(new InsnNode(Opcodes.DUP));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false));
        h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
        h.instructions.add(lOk);
        if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_APPEND, 1, new Object[]{"net/minecraft/world/entity/ai/goal/WrappedGoal"}, 0, null));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
        h.instructions.add(new InsnNode(Opcodes.POP));
        h.instructions.add(lNext);
        if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_CHOP, 1, null, 0, null));
        h.instructions.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
        h.instructions.add(lDone);
        if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{"java/util/Set", "java/util/ArrayList"}, 0, new Object[]{}));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        LabelNode lRetList = new LabelNode();
        h.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, lRetList));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Collections", "emptyList", "()Ljava/util/List;", false));
        h.instructions.add(new InsnNode(Opcodes.ARETURN));
        h.instructions.add(lRetList);
        if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.instructions.add(new InsnNode(Opcodes.ARETURN));
        h.maxStack = 2;
        h.maxLocals = 4;
        cn.methods.add(h);
        st.notes.add(cn.name + ".tick: Set.stream().filter().toList() -> lazy zero-alloc loop");
        return true;
    }

    // -------------------------------------------------------------------------
    // 10. Tinkers-Suite-26.4.jar
    // -------------------------------------------------------------------------

    private static boolean patchMantleRecipeHelper(ClassNode cn, boolean emitFrames, Stats st) {
        MethodNode mn = findMethod(cn, "getRecipes", "(Lnet/minecraft/world/item/crafting/RecipeMap;Lnet/minecraft/world/item/crafting/RecipeType;Ljava/lang/Class;)Ljava/util/List;");
        if (mn == null || hasMethod(cn, "oalgo$collectTypedRecipes")) return false;
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) mn.localVariables.clear();
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/crafting/RecipeMap", "byType",
            "(Lnet/minecraft/world/item/crafting/RecipeType;)Ljava/util/Collection;", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$collectTypedRecipes",
            "(Ljava/util/Collection;Ljava/lang/Class;)Ljava/util/List;", false));
        mn.instructions.add(new InsnNode(Opcodes.ARETURN));

        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$collectTypedRecipes", "(Ljava/util/Collection;Ljava/lang/Class;)Ljava/util/List;", null, null);
        LabelNode lLoop = new LabelNode(), lDone = new LabelNode(), lNext = new LabelNode();
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "isEmpty", "()Z", true));
        LabelNode lNonEmpty = new LabelNode();
        h.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lNonEmpty));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/List", "of", "()Ljava/util/List;", true));
        h.instructions.add(new InsnNode(Opcodes.ARETURN));
        h.instructions.add(lNonEmpty);
        if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        h.instructions.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        h.instructions.add(new InsnNode(Opcodes.DUP));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "size", "()I", true));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "(I)V", false));
        h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "iterator", "()Ljava/util/Iterator;", true));
        h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
        h.instructions.add(lLoop);
        if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_APPEND, 2, new Object[]{"java/util/ArrayList", "java/util/Iterator"}, 0, null));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        h.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lDone));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        h.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/item/crafting/RecipeHolder"));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/crafting/RecipeHolder", "value", "()Lnet/minecraft/world/item/crafting/Recipe;", false));
        h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 4));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "isInstance", "(Ljava/lang/Object;)Z", false));
        h.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lNext));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
        h.instructions.add(new InsnNode(Opcodes.POP));
        h.instructions.add(lNext);
        if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        h.instructions.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
        h.instructions.add(lDone);
        if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{"java/util/Collection", "java/lang/Class", "java/util/ArrayList"}, 0, new Object[]{}));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        h.instructions.add(new InsnNode(Opcodes.ARETURN));
        h.maxStack = 3;
        h.maxLocals = 5;
        cn.methods.add(h);
        st.notes.add("Mantle RecipeHelper.getRecipes: stream().map().filter().map().toList() -> pre-sized ArrayList loop");
        return true;
    }

    private static boolean patchMantleShapedFallback(ClassNode cn, boolean emitFrames, Stats st) {
        MethodNode mn = findMethod(cn, "matches", "(Lnet/minecraft/world/item/crafting/CraftingInput;Lnet/minecraft/world/level/Level;)Z");
        if (mn == null || hasMethod(cn, "oalgo$noneAltMatches")) return false;
        AbstractInsnNode stCall = null, noneMatch = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m && "java/util/List".equals(m.owner) && "stream".equals(m.name)) stCall = m;
            else if (stCall != null && n instanceof MethodInsnNode m && "java/util/stream/Stream".equals(m.owner) && "noneMatch".equals(m.name)) {
                noneMatch = m;
                break;
            }
        }
        if (stCall == null || noneMatch == null) return false;
        AbstractInsnNode cur = stCall;
        while (cur != noneMatch) {
            AbstractInsnNode nxt = cur.getNext();
            mn.instructions.remove(cur);
            cur = nxt;
        }
        mn.instructions.insertBefore(noneMatch, new VarInsnNode(Opcodes.ALOAD, 4));
        mn.instructions.insertBefore(noneMatch, new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.insertBefore(noneMatch, new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.set(noneMatch, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$noneAltMatches",
            "(Ljava/util/List;Lnet/minecraft/world/item/crafting/RecipeManager;Lnet/minecraft/world/item/crafting/CraftingInput;Lnet/minecraft/world/level/Level;)Z", false));

        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$noneAltMatches",
            "(Ljava/util/List;Lnet/minecraft/world/item/crafting/RecipeManager;Lnet/minecraft/world/item/crafting/CraftingInput;Lnet/minecraft/world/level/Level;)Z", null, null);
        LabelNode lLoop = new LabelNode(), lDone = new LabelNode(), lNext = new LabelNode();
        h.instructions.add(new InsnNode(Opcodes.ICONST_0));
        h.instructions.add(new VarInsnNode(Opcodes.ISTORE, 4));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        h.instructions.add(new VarInsnNode(Opcodes.ISTORE, 5));
        h.instructions.add(lLoop);
        if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_APPEND, 2, new Object[]{Opcodes.INTEGER, Opcodes.INTEGER}, 0, null));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 4));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 5));
        h.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/core/registries/Registries", "RECIPE", "Lnet/minecraft/resources/ResourceKey;"));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 4));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        h.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/resources/Identifier"));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/resources/ResourceKey", "create",
            "(Lnet/minecraft/resources/ResourceKey;Lnet/minecraft/resources/Identifier;)Lnet/minecraft/resources/ResourceKey;", false));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/crafting/RecipeManager", "byKey",
            "(Lnet/minecraft/resources/ResourceKey;)Ljava/util/Optional;", false));
        h.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "orElse", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        h.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/item/crafting/RecipeHolder"));
        h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 6));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 6));
        h.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lNext));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 6));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/crafting/RecipeHolder", "value", "()Lnet/minecraft/world/item/crafting/Recipe;", false));
        h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 7));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 7));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Object", "getClass", "()Ljava/lang/Class;", false));
        h.instructions.add(new InsnNode(Opcodes.DUP));
        h.instructions.add(new LdcInsnNode(Type.getType("Lnet/minecraft/world/item/crafting/ShapedRecipe;")));
        LabelNode lMatchType = new LabelNode();
        h.instructions.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, lMatchType));
        h.instructions.add(new LdcInsnNode(Type.getType("Lnet/minecraft/world/item/crafting/ShapelessRecipe;")));
        h.instructions.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lNext));
        LabelNode lTest = new LabelNode();
        h.instructions.add(new JumpInsnNode(Opcodes.GOTO, lTest));
        h.instructions.add(lMatchType);
        if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_FULL, 8,
            new Object[]{"java/util/List", "net/minecraft/world/item/crafting/RecipeManager", "net/minecraft/world/item/crafting/CraftingInput",
                "net/minecraft/world/level/Level", Opcodes.INTEGER, Opcodes.INTEGER,
                "net/minecraft/world/item/crafting/RecipeHolder", "net/minecraft/world/item/crafting/Recipe"},
            1, new Object[]{"java/lang/Class"}));
        h.instructions.add(new InsnNode(Opcodes.POP));
        h.instructions.add(lTest);
        if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 7));
        h.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/item/crafting/CraftingRecipe"));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/world/item/crafting/CraftingRecipe", "matches",
            "(Lnet/minecraft/world/item/crafting/RecipeInput;Lnet/minecraft/world/level/Level;)Z", true));
        h.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lNext));
        h.instructions.add(new InsnNode(Opcodes.ICONST_0));
        h.instructions.add(new InsnNode(Opcodes.IRETURN));
        h.instructions.add(lNext);
        if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_FULL, 6,
            new Object[]{"java/util/List", "net/minecraft/world/item/crafting/RecipeManager", "net/minecraft/world/item/crafting/CraftingInput",
                "net/minecraft/world/level/Level", Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
        h.instructions.add(new IincInsnNode(4, 1));
        h.instructions.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
        h.instructions.add(lDone);
        if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        h.instructions.add(new InsnNode(Opcodes.ICONST_1));
        h.instructions.add(new InsnNode(Opcodes.IRETURN));
        h.maxStack = 5;
        h.maxLocals = 8;
        cn.methods.add(h);
        st.notes.add("ShapedFallbackRecipe.matches: 7-stage Stream pipeline -> zero-alloc loop");
        return true;
    }

    private static boolean patchTConMultiAlloying(ClassNode cn, boolean emitFrames, Stats st) {
        MethodNode mn = findMethod(cn, "getRecipes", "()Ljava/util/List;");
        if (mn == null || hasMethod(cn, "oalgo$collectValues")) return false;
        AbstractInsnNode mapCall = null, collectCall = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m && "java/util/stream/Stream".equals(m.owner) && "map".equals(m.name)) mapCall = prevReal(m);
            else if (mapCall != null && n instanceof MethodInsnNode m && "java/util/stream/Stream".equals(m.owner) && "collect".equals(m.name)) {
                collectCall = m;
                break;
            }
        }
        if (mapCall == null || collectCall == null) return false;
        AbstractInsnNode cur = mapCall;
        while (cur != collectCall) {
            AbstractInsnNode nxt = cur.getNext();
            mn.instructions.remove(cur);
            cur = nxt;
        }
        mn.instructions.set(collectCall, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$collectValues",
            "(Ljava/util/stream/Stream;)Ljava/util/List;", false));

        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$collectValues", "(Ljava/util/stream/Stream;)Ljava/util/List;", null, null);
        LabelNode lLoop = new LabelNode(), lDone = new LabelNode();
        h.instructions.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        h.instructions.add(new InsnNode(Opcodes.DUP));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false));
        h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/stream/Stream", "iterator", "()Ljava/util/Iterator;", true));
        h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
        h.instructions.add(lLoop);
        if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_APPEND, 2, new Object[]{"java/util/ArrayList", "java/util/Iterator"}, 0, null));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        h.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lDone));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        h.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/item/crafting/RecipeHolder"));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/crafting/RecipeHolder", "value", "()Lnet/minecraft/world/item/crafting/Recipe;", false));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
        h.instructions.add(new InsnNode(Opcodes.POP));
        h.instructions.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
        h.instructions.add(lDone);
        if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_CHOP, 1, null, 0, null));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.instructions.add(new InsnNode(Opcodes.ARETURN));
        h.maxStack = 2;
        h.maxLocals = 3;
        cn.methods.add(h);
        st.notes.add("MultiAlloyingModule.getRecipes: Stream.map().collect() -> zero-lambda Iterator loop");
        return true;
    }

    // -------------------------------------------------------------------------
    // 12. Puffish-Suite-26.4.jar
    // -------------------------------------------------------------------------

    private static boolean patchPuffishCalculationImpl(ClassNode cn, boolean emitFrames, Stats st) {
        MethodNode mn = findMethod(cn, "evaluate", "(Ljava/lang/Object;)D");
        if (mn == null || hasMethod(cn, "oalgo$evalSum")) return false;
        if (findMethod(cn, "lambda$evaluate$0", "(Ljava/lang/Object;Lnet/puffish/skillsmod/calculation/CalculationCase;)D") == null) return false;
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) mn.localVariables.clear();
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name, "oalgo$evalSum", "(Ljava/lang/Object;)D", false));
        mn.instructions.add(new InsnNode(Opcodes.DRETURN));

        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC, "oalgo$evalSum", "(Ljava/lang/Object;)D", null, null);
        LabelNode lLoop = new LabelNode(), lDone = new LabelNode();
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "cases", "Ljava/util/List;"));
        h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
        h.instructions.add(new InsnNode(Opcodes.DCONST_0));
        h.instructions.add(new VarInsnNode(Opcodes.DSTORE, 3));
        h.instructions.add(new InsnNode(Opcodes.ICONST_0));
        h.instructions.add(new VarInsnNode(Opcodes.ISTORE, 5));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        h.instructions.add(new VarInsnNode(Opcodes.ISTORE, 6));
        h.instructions.add(lLoop);
        if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_FULL, 6,
            new Object[]{cn.name, "java/lang/Object", "java/util/List", Opcodes.DOUBLE, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
        // Double occupies 2 local slots (3,4), so ASM frame types list has 6 slots [this, obj, list, DOUBLE, INT, INT] = 7 local slots! Correct.
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 5));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 6));
        h.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));
        h.instructions.add(new VarInsnNode(Opcodes.DLOAD, 3));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 5));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        h.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/puffish/skillsmod/calculation/CalculationCase"));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name, "lambda$evaluate$0",
            "(Ljava/lang/Object;Lnet/puffish/skillsmod/calculation/CalculationCase;)D", false));
        h.instructions.add(new InsnNode(Opcodes.DADD));
        h.instructions.add(new VarInsnNode(Opcodes.DSTORE, 3));
        h.instructions.add(new IincInsnNode(5, 1));
        h.instructions.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
        h.instructions.add(lDone);
        if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        h.instructions.add(new VarInsnNode(Opcodes.DLOAD, 3));
        h.instructions.add(new InsnNode(Opcodes.DRETURN));
        h.maxStack = 6;
        h.maxLocals = 7;
        cn.methods.add(h);
        st.notes.add("CalculationImpl.evaluate: List.stream().mapToDouble().sum() -> zero-alloc loop");
        return true;
    }

    // -------------------------------------------------------------------------
    // 14. Darkhax-Suite-26.4.jar
    // -------------------------------------------------------------------------

    private static boolean patchDarkhaxRuleGroup(ClassNode cn, boolean emitFrames, Stats st) {
        if (hasMethod(cn, "oalgo$match")) return false;
        boolean changed = false;
        // mode: 0 = anyMatch, 1 = allMatch, 2 = noneMatch
        String[] names = {"anyMatch", "allMatch", "noneMatch"};
        for (int mode = 0; mode < 3; mode++) {
            MethodNode mn = findMethod(cn, names[mode], "(Ljava/lang/Object;)Z");
            if (mn == null) continue;
            mn.instructions.clear();
            mn.tryCatchBlocks.clear();
            if (mn.localVariables != null) mn.localVariables.clear();
            mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            mn.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "predicates", "Ljava/util/List;"));
            mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            mn.instructions.add(new InsnNode(Opcodes.ICONST_0 + mode));
            mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$match",
                "(Ljava/util/List;Ljava/lang/Object;I)Z", false));
            mn.instructions.add(new InsnNode(Opcodes.IRETURN));
            changed = true;
        }
        if (!changed) return false;
        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$match", "(Ljava/util/List;Ljava/lang/Object;I)Z", null, null);
        LabelNode lLoop = new LabelNode(), lDone = new LabelNode(), lNext = new LabelNode();
        h.instructions.add(new InsnNode(Opcodes.ICONST_0));
        h.instructions.add(new VarInsnNode(Opcodes.ISTORE, 3));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        h.instructions.add(new VarInsnNode(Opcodes.ISTORE, 4));
        h.instructions.add(lLoop);
        if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_APPEND, 2, new Object[]{Opcodes.INTEGER, Opcodes.INTEGER}, 0, null));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 4));
        h.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        h.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/function/Predicate"));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/function/Predicate", "test", "(Ljava/lang/Object;)Z", true));
        h.instructions.add(new VarInsnNode(Opcodes.ISTORE, 5));
        // anyMatch (0): if true return true
        // allMatch (1): if false return false
        // noneMatch (2): if true return false
        LabelNode lCheck1 = new LabelNode(), lCheck2 = new LabelNode();
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
        h.instructions.add(new JumpInsnNode(Opcodes.IFNE, lCheck1));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 5));
        h.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lNext));
        h.instructions.add(new InsnNode(Opcodes.ICONST_1));
        h.instructions.add(new InsnNode(Opcodes.IRETURN));
        h.instructions.add(lCheck1);
        if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_APPEND, 1, new Object[]{Opcodes.INTEGER}, 0, null));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
        h.instructions.add(new InsnNode(Opcodes.ICONST_1));
        h.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lCheck2));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 5));
        h.instructions.add(new JumpInsnNode(Opcodes.IFNE, lNext));
        h.instructions.add(new InsnNode(Opcodes.ICONST_0));
        h.instructions.add(new InsnNode(Opcodes.IRETURN));
        h.instructions.add(lCheck2);
        if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 5));
        h.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lNext));
        h.instructions.add(new InsnNode(Opcodes.ICONST_0));
        h.instructions.add(new InsnNode(Opcodes.IRETURN));
        h.instructions.add(lNext);
        if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_CHOP, 1, null, 0, null));
        h.instructions.add(new IincInsnNode(3, 1));
        h.instructions.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
        h.instructions.add(lDone);
        if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        // default return: anyMatch -> false, allMatch/noneMatch -> true
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
        LabelNode lRetTrue = new LabelNode();
        h.instructions.add(new JumpInsnNode(Opcodes.IFNE, lRetTrue));
        h.instructions.add(new InsnNode(Opcodes.ICONST_0));
        h.instructions.add(new InsnNode(Opcodes.IRETURN));
        h.instructions.add(lRetTrue);
        if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        h.instructions.add(new InsnNode(Opcodes.ICONST_1));
        h.instructions.add(new InsnNode(Opcodes.IRETURN));
        h.maxStack = 2;
        h.maxLocals = 6;
        cn.methods.add(h);
        st.notes.add("RuleGroup.{any,all,none}Match: 3x List.stream() -> zero-alloc loop");
        return true;
    }

    // -------------------------------------------------------------------------
    // 15. Placebo-Suite-26.4.jar
    // -------------------------------------------------------------------------

    private static boolean patchPlaceboRandomAttributeModifier(ClassNode cn, Stats st) {
        MethodNode mn = findMethod(cn, "apply", "(Lnet/minecraft/resources/Identifier;Lnet/minecraft/util/RandomSource;Lnet/minecraft/world/entity/LivingEntity;)V");
        if (mn == null) return false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "java/util/Optional".equals(mi.owner) && "get".equals(mi.name) && "()Ljava/lang/Object;".equals(mi.desc)) {
                AbstractInsnNode prev = prevReal(mi);
                if (prev instanceof MethodInsnNode pm && "unwrapKey".equals(pm.name)) {
                    mn.instructions.insertBefore(mi, new InsnNode(Opcodes.ACONST_NULL));
                    mn.instructions.set(mi, new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional",
                        "orElse", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
                    st.notes.add("RandomAttributeModifier.apply: unwrapKey().get() -> orElse(null)");
                    return true;
                }
            }
        }
        return false;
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


def run_targeted(mode: str, jars: list[Path], asm_dir: str | None = None) -> int:
    javac, java = find_java_tools()
    asm_cp = find_asm_classpath(asm_dir)
    with tempfile.TemporaryDirectory(prefix="oalgo_mm_") as tmpdir:
        src = Path(tmpdir) / "MegaMagicPatcher.java"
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

        cmd = [java, "-cp", f"{tmpdir}{cp_sep}{asm_cp}", "MegaMagicPatcher", mode, *[str(j) for j in jars]]
        run = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")
        sys.stdout.write(run.stdout)
        if run.returncode == 0 and mode == "apply":
            for j in jars:
                verify_zip_integrity(j)
        return run.returncode


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="OalgoCraft Mega-Swarm Slice 3 Magic/RPG/Tinkers patcher")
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
        print("ERROR: No target Slice 3 JARs found.", file=sys.stderr)
        return 2

    mode = "apply" if args.apply else "check"
    rc1 = run_targeted(mode, jars, asm_dir=args.asm_dir)
    if rc1 == 2:
        return 2
    rc2 = j25_opt_core.run_engine(mode, jars, asm_dir=args.asm_dir)
    if rc2 == 2:
        return 2
    if mode == "check":
        return 1 if (rc1 == 1 or rc2 == 1) else 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
