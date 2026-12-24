#!/usr/bin/env python3
"""Swarm Run 4 (MC 26.4) Oritech (N1) & Create Ore Excavation (N3) patcher & verifier.

Deterministic, idempotent --apply / --check script for MC 26.4 / NeoForge 26.4.0.32-beta.
Preserves ZipEntry STORED + CRC32 + size on nested .jar entries and cleans up temp files.

Target jars (2):
1. oritech-2.0.0-exp18.jar (N1 — FATAL client tick crash `Missing registry: oritech:augments`):
   - `rearth/oritech/Oritech`:
     Adds `private static void oalgo$onNewDatapackRegistry(NewDatapackRegistryEvent)` calling
     `event.worldRegistry(AugmentContent.AUGMENT_REGISTRY_KEY, AugmentData.CODEC, AugmentData.CODEC)`
     (NeoForge 26.4 replacement for `DataPackRegistryEvent.NewRegistry.dataPackRegistry`,
     synced to clients for the 31 JSONs under `data/oritech/oritech/augments/augment/*.json`)
     and registers it via `modBus.addListener(NewDatapackRegistryEvent.class, ...)` at the end
     of `Oritech.<init>(IEventBus, ModContainer)`. Leaves `OritechClient.class` untouched.
   - `rearth/oritech/block/entity/augmenter/PlayerAugments`:
     Adds `private static Registry oalgo$lookupAugments(RegistryAccess, ResourceKey)` using
     `RegistryAccess.lookup(key).orElse(null)` and guards all 3 `lookupOrThrow` sites
     (`getAllAugments` -> returns `AUGMENT_CACHE`, `getAugmentData` -> returns `null`,
     `getAllAugmentData` -> returns new empty `LinkedHashMap`).
2. createoreexcavation-26.4-1.6.8.jar (N3 — Netty recipe-sync encode NPE):
   - `com/tom/createores/recipe/ExtractorRecipe.toNetwork(RegistryFriendlyByteBuf)`:
     Replaces direct `GETFIELD ExtractorRecipe.output` (which is `null` before lazy init
     from `outputTemplate`) with `INVOKEVIRTUAL ExtractorRecipe.getOutput()`.

Usage:
    python port/tools/patch_swarm_run4_26_4.py --apply <mods_dir> [--asm-dir <path>]
    python port/tools/patch_swarm_run4_26_4.py --check <mods_dir> [--asm-dir <path>]
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from jar_tools import find_asm_jars as _find_asm_jars

ORITECH_JAR = "oritech-2.0.0-exp18.jar"
COE_JAR = "createoreexcavation-26.4-1.6.8.jar"

DEFAULT_JAVA_CANDIDATES: tuple[str, ...] = (
    str(Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local")) / "OalgoCraft" / "_client" / "runtime" / "java-25" / "bin" / "java.exe"),
    r"C:\Program Files\Eclipse Adoptium\jdk-21.0.12.8-hotspot\bin\java.exe",
)
DEFAULT_JAVAC_CANDIDATES: tuple[str, ...] = (
    r"C:\Program Files\Eclipse Adoptium\jdk-21.0.12.8-hotspot\bin\javac.exe",
)
DEFAULT_ASM_ROOTS: tuple[str, ...] = (
    str(Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local")) / "OalgoCraft" / "_client" / "libraries" / "org" / "ow2" / "asm"),
)

JAVA_PATCHER_SOURCE = r"""
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.util.CheckClassAdapter;

import java.io.*;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;

public final class SwarmRun4AsmPatcher {
    private static final String ORITECH_CLS = "rearth/oritech/Oritech";
    private static final String ORITECH_ENTRY = ORITECH_CLS + ".class";
    private static final String PA_CLS = "rearth/oritech/block/entity/augmenter/PlayerAugments";
    private static final String PA_ENTRY = PA_CLS + ".class";
    private static final String AUG_CONTENT_CLS = "rearth/oritech/init/datapack/AugmentContent";
    private static final String AUG_DATA_CLS = "rearth/oritech/init/datapack/AugmentData";
    private static final String NDRE_CLS = "net/neoforged/neoforge/registries/NewDatapackRegistryEvent";
    private static final String NDRE_DESC = "(L" + NDRE_CLS + ";)V";
    private static final String NDRE_HELPER = "oalgo$onNewDatapackRegistry";
    private static final String PA_HELPER = "oalgo$lookupAugments";
    private static final String PA_HELPER_DESC =
        "(Lnet/minecraft/core/RegistryAccess;Lnet/minecraft/resources/ResourceKey;)Lnet/minecraft/core/Registry;";

    private static final String EXT_CLS = "com/tom/createores/recipe/ExtractorRecipe";
    private static final String EXT_ENTRY = EXT_CLS + ".class";

    public static void main(String[] args) throws Exception {
        if (args.length != 3) {
            System.err.println("Usage: SwarmRun4AsmPatcher <apply|check> <oritechJar> <coeJar>");
            System.exit(2);
        }
        boolean apply = "apply".equals(args[0]);
        if (!apply && !"check".equals(args[0])) {
            System.err.println("Unknown mode: " + args[0]);
            System.exit(2);
        }
        Path oritechJar = Paths.get(args[1]);
        Path coeJar = Paths.get(args[2]);

        int pending = 0;
        pending += processOritech(oritechJar, apply);
        pending += processCoe(coeJar, apply);

        if (!apply && pending > 0) {
            System.out.println("ASM_SUMMARY pending=" + pending);
            System.exit(1);
        }
        System.out.println("ASM_SUMMARY pending=0");
    }

    private static Handle metafactory() {
        return new Handle(
            Opcodes.H_INVOKESTATIC,
            "java/lang/invoke/LambdaMetafactory",
            "metafactory",
            "(Ljava/lang/invoke/MethodHandles$Lookup;Ljava/lang/String;Ljava/lang/invoke/MethodType;"
                + "Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodHandle;Ljava/lang/invoke/MethodType;)"
                + "Ljava/lang/invoke/CallSite;",
            false
        );
    }

    private static int processOritech(Path jarPath, boolean apply) throws Exception {
        Map<String, byte[]> orig = readEntries(jarPath, List.of(ORITECH_ENTRY, PA_ENTRY));
        Map<String, byte[]> updates = new LinkedHashMap<>();
        int pending = 0;

        // 1a. Oritech.<init> + oalgo$onNewDatapackRegistry
        ClassNode oCn = readClass(orig.get(ORITECH_ENTRY));
        if (isOritechPatched(oCn)) {
            System.out.println("[ASM OK] " + jarPath.getFileName() + " :: " + ORITECH_ENTRY);
        } else if (!apply) {
            System.out.println("[ASM PENDING] " + jarPath.getFileName() + " :: " + ORITECH_ENTRY);
            pending++;
        } else {
            patchOritech(oCn);
            updates.put(ORITECH_ENTRY, writeAndCheck(oCn));
        }

        // 1b. PlayerAugments lookup guards
        ClassNode paCn = readClass(orig.get(PA_ENTRY));
        if (isPlayerAugmentsPatched(paCn)) {
            System.out.println("[ASM OK] " + jarPath.getFileName() + " :: " + PA_ENTRY);
        } else if (!apply) {
            System.out.println("[ASM PENDING] " + jarPath.getFileName() + " :: " + PA_ENTRY);
            pending++;
        } else {
            patchPlayerAugments(paCn);
            updates.put(PA_ENTRY, writeAndCheck(paCn));
        }

        if (apply && !updates.isEmpty()) {
            rewriteJar(jarPath, updates);
            for (String k : updates.keySet()) {
                System.out.println("[ASM PATCHED] " + jarPath.getFileName() + " :: " + k);
            }
        }
        return pending;
    }

    private static boolean isOritechPatched(ClassNode cn) {
        boolean hasHelper = false;
        boolean ctorWired = false;
        for (MethodNode mn : cn.methods) {
            if (NDRE_HELPER.equals(mn.name) && NDRE_DESC.equals(mn.desc)) {
                hasHelper = true;
            } else if ("<init>".equals(mn.name)
                    && "(Lnet/neoforged/bus/api/IEventBus;Lnet/neoforged/fml/ModContainer;)V".equals(mn.desc)) {
                for (AbstractInsnNode insn : mn.instructions) {
                    if (insn instanceof InvokeDynamicInsnNode indy
                            && indy.bsmArgs != null && indy.bsmArgs.length >= 2
                            && indy.bsmArgs[1] instanceof Handle h
                            && ORITECH_CLS.equals(h.getOwner())
                            && NDRE_HELPER.equals(h.getName())) {
                        ctorWired = true;
                        break;
                    }
                }
            }
        }
        return hasHelper && ctorWired;
    }

    private static void patchOritech(ClassNode cn) {
        boolean hasHelper = cn.methods.stream()
            .anyMatch(mn -> NDRE_HELPER.equals(mn.name) && NDRE_DESC.equals(mn.desc));
        if (!hasHelper) {
            MethodNode helper = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                NDRE_HELPER, NDRE_DESC, null, null
            );
            InsnList hl = helper.instructions;
            hl.add(new VarInsnNode(Opcodes.ALOAD, 0));
            hl.add(new FieldInsnNode(Opcodes.GETSTATIC, AUG_CONTENT_CLS,
                "AUGMENT_REGISTRY_KEY", "Lnet/minecraft/resources/ResourceKey;"));
            hl.add(new FieldInsnNode(Opcodes.GETSTATIC, AUG_DATA_CLS,
                "CODEC", "Lcom/mojang/serialization/Codec;"));
            hl.add(new FieldInsnNode(Opcodes.GETSTATIC, AUG_DATA_CLS,
                "CODEC", "Lcom/mojang/serialization/Codec;"));
            hl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, NDRE_CLS, "worldRegistry",
                "(Lnet/minecraft/resources/ResourceKey;Lcom/mojang/serialization/Codec;Lcom/mojang/serialization/Codec;)V",
                false));
            hl.add(new InsnNode(Opcodes.RETURN));
            helper.maxStack = 4;
            helper.maxLocals = 1;
            cn.methods.add(helper);
        }

        MethodNode ctor = null;
        for (MethodNode mn : cn.methods) {
            if ("<init>".equals(mn.name)
                    && "(Lnet/neoforged/bus/api/IEventBus;Lnet/neoforged/fml/ModContainer;)V".equals(mn.desc)) {
                ctor = mn;
                break;
            }
        }
        if (ctor == null) {
            throw new IllegalStateException("Oritech.<init>(IEventBus, ModContainer) not found");
        }
        boolean already = false;
        for (AbstractInsnNode insn : ctor.instructions) {
            if (insn instanceof InvokeDynamicInsnNode indy
                    && indy.bsmArgs != null && indy.bsmArgs.length >= 2
                    && indy.bsmArgs[1] instanceof Handle h
                    && NDRE_HELPER.equals(h.getName())) {
                already = true;
                break;
            }
        }
        if (!already) {
            int inserted = 0;
            for (AbstractInsnNode insn : ctor.instructions.toArray()) {
                if (insn.getOpcode() == Opcodes.RETURN) {
                    InsnList hook = new InsnList();
                    hook.add(new VarInsnNode(Opcodes.ALOAD, 1));
                    hook.add(new LdcInsnNode(Type.getObjectType(NDRE_CLS)));
                    hook.add(new InvokeDynamicInsnNode(
                        "accept",
                        "()Ljava/util/function/Consumer;",
                        metafactory(),
                        Type.getMethodType("(Ljava/lang/Object;)V"),
                        new Handle(Opcodes.H_INVOKESTATIC, ORITECH_CLS, NDRE_HELPER, NDRE_DESC, false),
                        Type.getMethodType(NDRE_DESC)
                    ));
                    hook.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE,
                        "net/neoforged/bus/api/IEventBus", "addListener",
                        "(Ljava/lang/Class;Ljava/util/function/Consumer;)V", true));
                    ctor.instructions.insertBefore(insn, hook);
                    inserted++;
                }
            }
            if (inserted == 0) {
                throw new IllegalStateException("No RETURN found in Oritech.<init>");
            }
        }
    }

    private static boolean isPlayerAugmentsPatched(ClassNode cn) {
        boolean hasHelper = false;
        int remainingThrow = 0;
        for (MethodNode mn : cn.methods) {
            if (PA_HELPER.equals(mn.name) && PA_HELPER_DESC.equals(mn.desc)) {
                hasHelper = true;
            }
            for (AbstractInsnNode insn : mn.instructions) {
                if (insn instanceof MethodInsnNode mi
                        && "net/minecraft/core/RegistryAccess".equals(mi.owner)
                        && "lookupOrThrow".equals(mi.name)
                        && "(Lnet/minecraft/resources/ResourceKey;)Lnet/minecraft/core/Registry;".equals(mi.desc)) {
                    remainingThrow++;
                }
            }
        }
        return hasHelper && remainingThrow == 0;
    }

    private static void patchPlayerAugments(ClassNode cn) {
        boolean hasHelper = cn.methods.stream()
            .anyMatch(mn -> PA_HELPER.equals(mn.name) && PA_HELPER_DESC.equals(mn.desc));
        if (!hasHelper) {
            MethodNode helper = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                PA_HELPER, PA_HELPER_DESC, null, null
            );
            LabelNode nullLbl = new LabelNode();
            InsnList hl = helper.instructions;
            hl.add(new VarInsnNode(Opcodes.ALOAD, 0));
            hl.add(new JumpInsnNode(Opcodes.IFNULL, nullLbl));
            hl.add(new VarInsnNode(Opcodes.ALOAD, 0));
            hl.add(new VarInsnNode(Opcodes.ALOAD, 1));
            hl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE,
                "net/minecraft/core/RegistryAccess", "lookup",
                "(Lnet/minecraft/resources/ResourceKey;)Ljava/util/Optional;", true));
            hl.add(new InsnNode(Opcodes.ACONST_NULL));
            hl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                "java/util/Optional", "orElse", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
            hl.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/core/Registry"));
            hl.add(new InsnNode(Opcodes.ARETURN));
            hl.add(nullLbl);
            hl.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
            hl.add(new InsnNode(Opcodes.ACONST_NULL));
            hl.add(new InsnNode(Opcodes.ARETURN));
            helper.maxStack = 2;
            helper.maxLocals = 2;
            cn.methods.add(helper);
        }

        int patchedSites = 0;
        for (MethodNode mn : cn.methods) {
            for (AbstractInsnNode insn : mn.instructions.toArray()) {
                if (insn instanceof MethodInsnNode mi
                        && "net/minecraft/core/RegistryAccess".equals(mi.owner)
                        && "lookupOrThrow".equals(mi.name)
                        && "(Lnet/minecraft/resources/ResourceKey;)Lnet/minecraft/core/Registry;".equals(mi.desc)) {
                    InsnList rep = new InsnList();
                    LabelNode haveLbl = new LabelNode();
                    rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, PA_CLS, PA_HELPER, PA_HELPER_DESC, false));
                    rep.add(new InsnNode(Opcodes.DUP));
                    rep.add(new JumpInsnNode(Opcodes.IFNONNULL, haveLbl));
                    rep.add(new InsnNode(Opcodes.POP));
                    if ("getAllAugments".equals(mn.name)) {
                        rep.add(new FieldInsnNode(Opcodes.GETSTATIC, PA_CLS, "AUGMENT_CACHE", "Ljava/util/Map;"));
                        rep.add(new InsnNode(Opcodes.ARETURN));
                    } else if ("getAugmentData".equals(mn.name)) {
                        rep.add(new InsnNode(Opcodes.ACONST_NULL));
                        rep.add(new InsnNode(Opcodes.ARETURN));
                    } else if ("getAllAugmentData".equals(mn.name)) {
                        rep.add(new TypeInsnNode(Opcodes.NEW, "java/util/LinkedHashMap"));
                        rep.add(new InsnNode(Opcodes.DUP));
                        rep.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/LinkedHashMap", "<init>", "()V", false));
                        rep.add(new InsnNode(Opcodes.ARETURN));
                    } else {
                        throw new IllegalStateException("Unexpected lookupOrThrow in PlayerAugments." + mn.name);
                    }
                    rep.add(haveLbl);
                    rep.add(new FrameNode(Opcodes.F_SAME1, 0, null, 1, new Object[]{"net/minecraft/core/Registry"}));
                    mn.instructions.insertBefore(insn, rep);
                    mn.instructions.remove(insn);
                    patchedSites++;
                }
            }
        }
        if (patchedSites == 0 && !isPlayerAugmentsPatched(cn)) {
            throw new IllegalStateException("Failed to patch PlayerAugments lookupOrThrow sites");
        }
    }

    private static int processCoe(Path jarPath, boolean apply) throws Exception {
        Map<String, byte[]> orig = readEntries(jarPath, List.of(EXT_ENTRY));
        ClassNode cn = readClass(orig.get(EXT_ENTRY));

        MethodNode toNet = null;
        for (MethodNode mn : cn.methods) {
            if ("toNetwork".equals(mn.name)
                    && "(Lnet/minecraft/network/RegistryFriendlyByteBuf;)V".equals(mn.desc)) {
                toNet = mn;
                break;
            }
        }
        if (toNet == null) {
            throw new IllegalStateException("ExtractorRecipe.toNetwork not found");
        }

        FieldInsnNode badGet = null;
        boolean hasGetOutput = false;
        for (AbstractInsnNode insn : toNet.instructions) {
            if (insn instanceof FieldInsnNode fi
                    && fi.getOpcode() == Opcodes.GETFIELD
                    && EXT_CLS.equals(fi.owner)
                    && "output".equals(fi.name)
                    && "Lnet/neoforged/neoforge/fluids/FluidStack;".equals(fi.desc)) {
                badGet = fi;
            } else if (insn instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && EXT_CLS.equals(mi.owner)
                    && "getOutput".equals(mi.name)
                    && "()Lnet/neoforged/neoforge/fluids/FluidStack;".equals(mi.desc)) {
                hasGetOutput = true;
            }
        }

        if (badGet == null && hasGetOutput) {
            System.out.println("[ASM OK] " + jarPath.getFileName() + " :: " + EXT_ENTRY);
            return 0;
        }
        if (badGet == null) {
            throw new IllegalStateException("ExtractorRecipe.toNetwork lacks expected GETFIELD output and getOutput");
        }
        if (!apply) {
            System.out.println("[ASM PENDING] " + jarPath.getFileName() + " :: " + EXT_ENTRY);
            return 1;
        }
        toNet.instructions.set(badGet, new MethodInsnNode(
            Opcodes.INVOKEVIRTUAL, EXT_CLS, "getOutput",
            "()Lnet/neoforged/neoforge/fluids/FluidStack;", false
        ));
        rewriteJar(jarPath, Map.of(EXT_ENTRY, writeAndCheck(cn)));
        System.out.println("[ASM PATCHED] " + jarPath.getFileName() + " :: " + EXT_ENTRY);
        return 0;
    }

    private static Map<String, byte[]> readEntries(Path jarPath, List<String> names) throws Exception {
        if (!Files.isRegularFile(jarPath)) {
            throw new FileNotFoundException("Missing jar: " + jarPath);
        }
        Map<String, byte[]> out = new LinkedHashMap<>();
        try (ZipFile zf = new ZipFile(jarPath.toFile())) {
            for (String n : names) {
                ZipEntry ze = zf.getEntry(n);
                if (ze == null) throw new IllegalStateException("Missing entry " + n + " in " + jarPath);
                try (InputStream is = zf.getInputStream(ze)) {
                    out.put(n, is.readAllBytes());
                }
            }
        }
        return out;
    }

    private static ClassNode readClass(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);
        return cn;
    }

    private static byte[] writeAndCheck(ClassNode cn) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] bytes = cw.toByteArray();
        new ClassReader(bytes).accept(new CheckClassAdapter(new ClassVisitor(Opcodes.ASM9) {}, false), 0);
        return bytes;
    }

    private static void rewriteJar(Path jarPath, Map<String, byte[]> updates) throws Exception {
        Path tmpPath = jarPath.resolveSibling(jarPath.getFileName().toString() + ".swarmrun4.tmp");
        try {
            try (ZipFile inZip = new ZipFile(jarPath.toFile());
                 ZipOutputStream outZip = new ZipOutputStream(new BufferedOutputStream(Files.newOutputStream(tmpPath)))) {
                Enumeration<? extends ZipEntry> entries = inZip.entries();
                while (entries.hasMoreElements()) {
                    ZipEntry ze = entries.nextElement();
                    String name = ze.getName();
                    ZipEntry outEntry = new ZipEntry(name);
                    if (ze.getTime() > 0) outEntry.setTime(ze.getTime());
                    if (updates.containsKey(name)) {
                        outEntry.setMethod(ZipEntry.DEFLATED);
                        outZip.putNextEntry(outEntry);
                        outZip.write(updates.get(name));
                        outZip.closeEntry();
                    } else {
                        byte[] raw;
                        try (InputStream is = inZip.getInputStream(ze)) {
                            raw = is.readAllBytes();
                        }
                        boolean keepStored = ze.isDirectory()
                            || ze.getMethod() == ZipEntry.STORED
                            || name.toLowerCase(Locale.ROOT).endsWith(".jar");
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
                        outZip.write(raw);
                        outZip.closeEntry();
                    }
                }
            }
            Files.move(tmpPath, jarPath, StandardCopyOption.REPLACE_EXISTING);
        } catch (Throwable t) {
            Files.deleteIfExists(tmpPath);
            throw t;
        }
    }
}
"""


def _find_exe(candidates: tuple[str, ...], fallback: str) -> str:
    for c in candidates:
        if os.path.isfile(c):
            return c
    return fallback


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Apply or check Swarm Run 4 fixes (Oritech N1, Create Ore Excavation N3)."
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--apply", metavar="MODS_DIR", help="Apply Run 4 fixes in MODS_DIR.")
    mode.add_argument("--check", metavar="MODS_DIR", help="Check Run 4 fixes in MODS_DIR (exit 1 if pending).")
    parser.add_argument("--asm-dir", default=None, help="Optional path to OW2 ASM jars directory.")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    apply = args.apply is not None
    mods_dir = Path(args.apply if apply else args.check)
    if not mods_dir.is_dir():
        print(f"ERROR: mods directory not found: {mods_dir}", file=sys.stderr)
        return 2

    oritech_jar = mods_dir / ORITECH_JAR
    coe_jar = mods_dir / COE_JAR
    for jp in (oritech_jar, coe_jar):
        if not jp.is_file():
            print(f"ERROR: missing jar: {jp}", file=sys.stderr)
            return 2

    asm_jars = _find_asm_jars(args.asm_dir)
    cp = ";".join(str(p) for p in asm_jars)
    javac = _find_exe(DEFAULT_JAVAC_CANDIDATES, "javac")
    java = _find_exe(DEFAULT_JAVA_CANDIDATES, "java")

    with tempfile.TemporaryDirectory(prefix="swarm_run4_asm_") as td:
        td_path = Path(td)
        src = td_path / "SwarmRun4AsmPatcher.java"
        src.write_text(JAVA_PATCHER_SOURCE, encoding="utf-8")
        c_res = subprocess.run(
            [javac, "--release", "21", "-cp", cp, "-d", str(td_path), str(src)],
            capture_output=True,
            text=True,
        )
        if c_res.returncode != 0:
            print(f"javac failed:\n{c_res.stdout}{c_res.stderr}", file=sys.stderr)
            return 2
        mode = "apply" if apply else "check"
        r_res = subprocess.run(
            [java, "-cp", f"{td_path};{cp}", "SwarmRun4AsmPatcher", mode, str(oritech_jar), str(coe_jar)],
            capture_output=True,
            text=True,
        )
        if r_res.stdout.strip():
            print(r_res.stdout.strip())
        if r_res.stderr.strip():
            print(r_res.stderr.strip(), file=sys.stderr)
        return r_res.returncode


if __name__ == "__main__":
    raise SystemExit(main())
