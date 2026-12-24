#!/usr/bin/env python3
"""NeoForge 26.4.0.32-beta mod compatibility patcher and verifier (Python stdlib + OW2 ASM).

Applies reproducible ASM bytecode fixes for mods built against earlier NeoForge 26.4 betas
or merged multi-mod bundles:

1. NeoForge 26.4.0.32-beta API remapping & factory rewrites:
   - IContainerFactory -> ExtendedMenuSupplier
   - DeferredClientRegister ($MenuScreen, $BlockEntityRenderers, $EntityRenderers,
     $ParticleProviders) -> DependentDeferredRegister (+ rewrites private <init>(String)
     constructions to DependentDeferredRegister.create*(String))
   - RenderGuiEvent ($Pre, $Post) -> RenderHudEvent ($Pre, $Post)
   - RenderGuiLayerEvent ($Pre, $Post) -> RenderHudLayerEvent ($Pre, $Post)
   - VanillaGuiLayers -> VanillaHudLayers
2. Merged multi-mod jar @EventBusSubscriber scoping:
   - Adds explicit modid to unscoped @EventBusSubscriber annotations in merged jars
     (QoL-Bundle-26.4.jar, AE2-Suite-26.4.jar) so listeners do not register once per mod.
3. Ars Nouveau KeyHandler.MINECRAFT NPE fix:
   - Replaces GETSTATIC KeyHandler.MINECRAFT with INVOKESTATIC Minecraft.getInstance().

Usage:
    python port/tools/patch_neoforge_26_4_32.py --apply <mods_dir_or_jar>...
    python port/tools/patch_neoforge_26_4_32.py --check <mods_dir> [--neoforge-jar <path>]
"""

import argparse
import os
import struct
import subprocess
import sys
import tempfile
import tomllib
import zipfile
from pathlib import Path

from jar_tools import find_asm_paths as find_asm_jars

JAVA_PATCHER_SOURCE = r"""
import org.objectweb.asm.*;
import org.objectweb.asm.commons.*;
import org.objectweb.asm.tree.*;

import java.io.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;

public class NeoForge26432Patcher {
    private static final Map<String, String> REMAP = Map.ofEntries(
        Map.entry("net/neoforged/neoforge/network/IContainerFactory",
            "net/neoforged/neoforge/network/ExtendedMenuSupplier"),
        Map.entry("net/neoforged/neoforge/client/registries/DeferredClientRegister",
            "net/neoforged/neoforge/client/registries/DependentDeferredRegister"),
        Map.entry("net/neoforged/neoforge/client/registries/DeferredClientRegister$MenuScreen",
            "net/neoforged/neoforge/client/registries/DependentDeferredRegister$MenuScreen"),
        Map.entry("net/neoforged/neoforge/client/registries/DeferredClientRegister$BlockEntityRenderers",
            "net/neoforged/neoforge/client/registries/DependentDeferredRegister$BlockEntityRenderers"),
        Map.entry("net/neoforged/neoforge/client/registries/DeferredClientRegister$EntityRenderers",
            "net/neoforged/neoforge/client/registries/DependentDeferredRegister$EntityRenderers"),
        Map.entry("net/neoforged/neoforge/client/registries/DeferredClientRegister$ParticleProviders",
            "net/neoforged/neoforge/client/registries/DependentDeferredRegister$ParticleProviders"),
        Map.entry("net/neoforged/neoforge/client/event/RenderGuiEvent",
            "net/neoforged/neoforge/client/event/RenderHudEvent"),
        Map.entry("net/neoforged/neoforge/client/event/RenderGuiEvent$Post",
            "net/neoforged/neoforge/client/event/RenderHudEvent$Post"),
        Map.entry("net/neoforged/neoforge/client/event/RenderGuiEvent$Pre",
            "net/neoforged/neoforge/client/event/RenderHudEvent$Pre"),
        Map.entry("net/neoforged/neoforge/client/event/RenderGuiLayerEvent",
            "net/neoforged/neoforge/client/event/RenderHudLayerEvent"),
        Map.entry("net/neoforged/neoforge/client/event/RenderGuiLayerEvent$Pre",
            "net/neoforged/neoforge/client/event/RenderHudLayerEvent$Pre"),
        Map.entry("net/neoforged/neoforge/client/event/RenderGuiLayerEvent$Post",
            "net/neoforged/neoforge/client/event/RenderHudLayerEvent$Post"),
        Map.entry("net/neoforged/neoforge/client/gui/VanillaGuiLayers",
            "net/neoforged/neoforge/client/gui/VanillaHudLayers")
    );

    private static final Map<String, String> FACTORY_METHODS = Map.of(
        "net/neoforged/neoforge/client/registries/DeferredClientRegister$MenuScreen", "createMenuScreens",
        "net/neoforged/neoforge/client/registries/DeferredClientRegister$BlockEntityRenderers", "createBlockEntityRenderers",
        "net/neoforged/neoforge/client/registries/DeferredClientRegister$EntityRenderers", "createEntityRenderers",
        "net/neoforged/neoforge/client/registries/DeferredClientRegister$ParticleProviders", "createParticleProviders"
    );

    private static final Map<String, String> EBS_CLASS_TO_MODID = Map.of(
        "mrbysco/constructionstick/client/ClientHandler", "constructionstick",
        "mrbysco/constructionstick/client/KeybindHandler", "constructionstick",
        "mrbysco/constructionstick/client/RenderBlockPreview", "constructionstick",
        "mrbysco/constructionstick/data/ModData", "constructionstick",
        "appeng/server/testplots/SpawnTestTools", "ae2",
        "de/mari_023/ae2wtlib/AE2wtlibForge", "ae2wtlib"
    );

    private static final String ARS_KEY_HANDLER = "com/hollingsworth/arsnouveau/client/keybindings/KeyHandler";

    public static void main(String[] args) throws Exception {
        if (args.length < 2) {
            System.err.println("Usage: NeoForge26432Patcher <apply|check> <jar>...");
            System.exit(2);
        }
        String mode = args[0];
        int issues = 0;
        for (int i = 1; i < args.length; i++) {
            Path jar = Paths.get(args[i]);
            if ("apply".equals(mode)) {
                applyJar(jar);
            } else if ("check".equals(mode)) {
                issues += checkJar(jar);
            } else {
                throw new IllegalArgumentException("Unknown mode: " + mode);
            }
        }
        if ("check".equals(mode) && issues > 0) {
            System.exit(1);
        }
    }

    private static boolean needsApiPatch(byte[] bytes) {
        String s = new String(bytes, StandardCharsets.ISO_8859_1);
        return s.contains("DeferredClientRegister")
            || s.contains("IContainerFactory")
            || s.contains("RenderGuiEvent")
            || s.contains("RenderGuiLayerEvent")
            || s.contains("VanillaGuiLayers");
    }

    private static int checkJar(Path jarPath) throws Exception {
        String fname = jarPath.getFileName().toString();
        boolean isMerged = fname.contains("Bundle") || fname.contains("Suite");
        int issues = 0;
        try (ZipFile zf = new ZipFile(jarPath.toFile())) {
            Enumeration<? extends ZipEntry> en = zf.entries();
            while (en.hasMoreElements()) {
                ZipEntry e = en.nextElement();
                String name = e.getName();
                if (!name.endsWith(".class")) continue;
                String clsName = name.substring(0, name.length() - 6);
                byte[] b = zf.getInputStream(e).readAllBytes();
                if (isMerged && new String(b, StandardCharsets.ISO_8859_1).contains("EventBusSubscriber")) {
                    ClassNode cn = new ClassNode();
                    new ClassReader(b).accept(cn, ClassReader.SKIP_CODE | ClassReader.SKIP_DEBUG);
                    if (cn.visibleAnnotations != null) {
                        for (AnnotationNode an : cn.visibleAnnotations) {
                            if (an.desc.equals("Lnet/neoforged/fml/common/EventBusSubscriber;")) {
                                boolean hasModid = false;
                                if (an.values != null) {
                                    for (int i = 0; i < an.values.size(); i += 2) {
                                        if ("modid".equals(an.values.get(i)) && an.values.get(i + 1) != null
                                                && !an.values.get(i + 1).toString().isEmpty()) {
                                            hasModid = true;
                                        }
                                    }
                                }
                                if (!hasModid) {
                                    System.out.println("UNSCOPED_EBS: " + fname + " :: " + clsName);
                                    issues++;
                                }
                            }
                        }
                    }
                }
                if (ARS_KEY_HANDLER.equals(clsName)) {
                    ClassNode cn = new ClassNode();
                    new ClassReader(b).accept(cn, 0);
                    for (MethodNode mn : cn.methods) {
                        for (AbstractInsnNode insn : mn.instructions.toArray()) {
                            if (insn instanceof FieldInsnNode fi
                                    && fi.getOpcode() == Opcodes.GETSTATIC
                                    && fi.owner.equals(ARS_KEY_HANDLER)
                                    && fi.name.equals("MINECRAFT")
                                    && fi.desc.equals("Lnet/minecraft/client/Minecraft;")) {
                                System.out.println("ARS_STATIC_MC: " + fname + " :: " + mn.name);
                                issues++;
                            }
                        }
                    }
                }
            }
        }
        return issues;
    }

    private static void applyJar(Path jarPath) throws Exception {
        String fname = jarPath.getFileName().toString();
        boolean isMerged = fname.contains("Bundle") || fname.contains("Suite");
        boolean anyChanged = false;
        int apiClasses = 0, factoryRewrites = 0, ebsScoped = 0, arsReplaced = 0;

        Path tmp = jarPath.resolveSibling(fname + ".compat.tmp");
        try (ZipFile zf = new ZipFile(jarPath.toFile());
             ZipOutputStream zos = new ZipOutputStream(Files.newOutputStream(tmp))) {
            Enumeration<? extends ZipEntry> en = zf.entries();
            while (en.hasMoreElements()) {
                ZipEntry e = en.nextElement();
                String name = e.getName();
                if (name.startsWith("META-INF/") && (name.endsWith(".SF") || name.endsWith(".RSA") || name.endsWith(".DSA"))) {
                    continue;
                }
                byte[] bytes = zf.getInputStream(e).readAllBytes();
                if (name.endsWith(".class")) {
                    String clsName = name.substring(0, name.length() - 6);
                    boolean doApi = needsApiPatch(bytes);
                    String ebsModId = isMerged ? EBS_CLASS_TO_MODID.get(clsName) : null;
                    boolean doArs = ARS_KEY_HANDLER.equals(clsName);

                    if (doApi || ebsModId != null || doArs) {
                        ClassNode cn = new ClassNode();
                        new ClassReader(bytes).accept(cn, 0);
                        boolean modified = false;

                        if (doApi) {
                            for (MethodNode mn : cn.methods) {
                                for (AbstractInsnNode insn : mn.instructions.toArray()) {
                                    if (insn instanceof MethodInsnNode mi
                                            && mi.getOpcode() == Opcodes.INVOKESPECIAL
                                            && mi.name.equals("<init>")
                                            && mi.desc.equals("(Ljava/lang/String;)V")
                                            && FACTORY_METHODS.containsKey(mi.owner)) {
                                        String factoryName = FACTORY_METHODS.get(mi.owner);
                                        AbstractInsnNode cur = mi.getPrevious();
                                        AbstractInsnNode newNode = null, dupNode = null;
                                        while (cur != null) {
                                            if (cur instanceof TypeInsnNode ti
                                                    && ti.getOpcode() == Opcodes.NEW
                                                    && ti.desc.equals(mi.owner)) {
                                                AbstractInsnNode next = ti.getNext();
                                                if (next != null && next.getOpcode() == Opcodes.DUP) {
                                                    newNode = ti;
                                                    dupNode = next;
                                                    break;
                                                }
                                            }
                                            cur = cur.getPrevious();
                                        }
                                        if (newNode == null) {
                                            throw new IllegalStateException("Missing NEW+DUP for " + mi.owner + " in " + cn.name + "." + mn.name);
                                        }
                                        mn.instructions.remove(newNode);
                                        mn.instructions.remove(dupNode);
                                        String retType = "L" + REMAP.get(mi.owner) + ";";
                                        mn.instructions.set(mi, new MethodInsnNode(
                                            Opcodes.INVOKESTATIC,
                                            "net/neoforged/neoforge/client/registries/DependentDeferredRegister",
                                            factoryName,
                                            "(Ljava/lang/String;)" + retType,
                                            false
                                        ));
                                        factoryRewrites++;
                                    }
                                }
                            }
                            apiClasses++;
                            modified = true;
                        }

                        if (ebsModId != null && cn.visibleAnnotations != null) {
                            for (AnnotationNode an : cn.visibleAnnotations) {
                                if (an.desc.equals("Lnet/neoforged/fml/common/EventBusSubscriber;")) {
                                    if (an.values == null) an.values = new ArrayList<>();
                                    boolean hasModid = false;
                                    for (int i = 0; i < an.values.size(); i += 2) {
                                        if ("modid".equals(an.values.get(i))) {
                                            if (!ebsModId.equals(an.values.get(i + 1))) {
                                                an.values.set(i + 1, ebsModId);
                                                ebsScoped++;
                                                modified = true;
                                            }
                                            hasModid = true;
                                            break;
                                        }
                                    }
                                    if (!hasModid) {
                                        an.values.add("modid");
                                        an.values.add(ebsModId);
                                        ebsScoped++;
                                        modified = true;
                                    }
                                }
                            }
                        }

                        if (doArs) {
                            for (MethodNode mn : cn.methods) {
                                for (AbstractInsnNode insn : mn.instructions.toArray()) {
                                    if (insn instanceof FieldInsnNode fi
                                            && fi.getOpcode() == Opcodes.GETSTATIC
                                            && fi.owner.equals(ARS_KEY_HANDLER)
                                            && fi.name.equals("MINECRAFT")
                                            && fi.desc.equals("Lnet/minecraft/client/Minecraft;")) {
                                        mn.instructions.set(fi, new MethodInsnNode(
                                            Opcodes.INVOKESTATIC,
                                            "net/minecraft/client/Minecraft",
                                            "getInstance",
                                            "()Lnet/minecraft/client/Minecraft;",
                                            false
                                        ));
                                        arsReplaced++;
                                        modified = true;
                                    }
                                }
                            }
                        }

                        if (modified) {
                            ClassWriter cw = new ClassWriter(0);
                            ClassVisitor cv = doApi ? new ClassRemapper(cw, new SimpleRemapper(REMAP)) : cw;
                            cn.accept(cv);
                            bytes = cw.toByteArray();
                            anyChanged = true;
                        }
                    }
                }
                if (name.equals("snownee/jade/impl/WailaCommonRegistration.class")) {
                    ClassReader cr = new ClassReader(bytes);
                    ClassNode cn = new ClassNode();
                    cr.accept(cn, 0);
                    boolean jadeChanged = false;
                    for (MethodNode mn : cn.methods) {
                        if (mn.name.equals("checkDataProvider") && mn.desc.equals("(Lsnownee/jade/api/IServerDataProvider;)V")
                                && mn.instructions.size() > 2) {
                            mn.instructions.clear();
                            mn.tryCatchBlocks.clear();
                            mn.localVariables = null;
                            mn.instructions.add(new InsnNode(Opcodes.RETURN));
                            jadeChanged = true;
                        }
                    }
                    if (jadeChanged) {
                        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
                        cn.accept(cw);
                        bytes = cw.toByteArray();
                        anyChanged = true;
                    }
                }
                if (name.equals("com/matyrobbrt/mekanisticrouters/jei/MRJeiPlugin.class")) {
                    ClassReader cr = new ClassReader(bytes);
                    ClassNode cn = new ClassNode();
                    cr.accept(cn, 0);
                    MethodNode init = null, regAliases = null;
                    for (MethodNode mn : cn.methods) {
                        if (mn.name.equals("<init>") && mn.desc.equals("()V")) init = mn;
                        if (mn.name.equals("registerIngredientAliases")) regAliases = mn;
                    }
                    if (init != null && regAliases != null) {
                        List<AbstractInsnNode> toMove = new ArrayList<>();
                        boolean afterSuper = false;
                        for (AbstractInsnNode insn : init.instructions) {
                            if (insn instanceof MethodInsnNode min && min.owner.equals("java/lang/Object") && min.name.equals("<init>")) {
                                afterSuper = true;
                                continue;
                            }
                            if (afterSuper) {
                                if (insn.getOpcode() == Opcodes.RETURN) break;
                                if (insn.getOpcode() != -1) toMove.add(insn);
                            }
                        }
                        if (!toMove.isEmpty()) {
                            InsnList moved = new InsnList();
                            for (AbstractInsnNode insn : toMove) {
                                init.instructions.remove(insn);
                                moved.add(insn);
                            }
                            regAliases.instructions.insert(moved);
                            ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
                            cn.accept(cw);
                            bytes = cw.toByteArray();
                            anyChanged = true;
                        }
                    }
                }
                if (name.endsWith("-mod.jar") && name.contains("sodium")) {
                    ByteArrayOutputStream innerOut = new ByteArrayOutputStream();
                    boolean sodChanged = false;
                    try (ZipInputStream iz = new ZipInputStream(new ByteArrayInputStream(bytes));
                         ZipOutputStream oz = new ZipOutputStream(innerOut)) {
                        ZipEntry ie;
                        while ((ie = iz.getNextEntry()) != null) {
                            byte[] ib = iz.readAllBytes();
                            if (ie.getName().equals("net/caffeinemc/mods/sodium/client/checks/ResourcePackScanner.class")) {
                                ClassReader cr = new ClassReader(ib);
                                ClassNode cn = new ClassNode();
                                cr.accept(cn, 0);
                                for (MethodNode mn : cn.methods) {
                                    if (mn.name.equals("isExternalResourcePack") && mn.desc.equals("(Lnet/minecraft/server/packs/PackResources;)Z")) {
                                        boolean already = false;
                                        for (AbstractInsnNode insn : mn.instructions) {
                                            if (insn instanceof LdcInsnNode ldc && "mod/neoforge".equals(ldc.cst)) {
                                                already = true;
                                                break;
                                            }
                                        }
                                        if (!already) {
                                            InsnList prefix = new InsnList();
                                            LabelNode cont = new LabelNode();
                                            prefix.add(new LdcInsnNode("mod/neoforge"));
                                            prefix.add(new VarInsnNode(Opcodes.ALOAD, 0));
                                            prefix.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE,
                                                "net/minecraft/server/packs/PackResources", "packId", "()Ljava/lang/String;", true));
                                            prefix.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                                                "java/lang/String", "equals", "(Ljava/lang/Object;)Z", false));
                                            prefix.add(new JumpInsnNode(Opcodes.IFEQ, cont));
                                            prefix.add(new InsnNode(Opcodes.ICONST_0));
                                            prefix.add(new InsnNode(Opcodes.IRETURN));
                                            prefix.add(cont);
                                            prefix.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
                                            mn.instructions.insert(prefix);
                                            sodChanged = true;
                                        }
                                    }
                                }
                                if (sodChanged) {
                                    ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
                                    cn.accept(cw);
                                    ib = cw.toByteArray();
                                }
                            }
                            oz.putNextEntry(new ZipEntry(ie.getName()));
                            oz.write(ib);
                            oz.closeEntry();
                        }
                    }
                    if (sodChanged) {
                        bytes = innerOut.toByteArray();
                        anyChanged = true;
                    }
                }
                if (name.equals("com/Polarice3/Goety/client/events/ClientEvents.class")) {
                    ClassReader cr = new ClassReader(bytes);
                    ClassNode cn = new ClassNode();
                    cr.accept(cn, 0);
                    boolean goetyChanged = false;
                    for (MethodNode mn : cn.methods) {
                        if (mn.name.equals("KeyInputs") && mn.desc.equals("(Lnet/neoforged/neoforge/client/event/InputEvent$Key;)V")) {
                            boolean already = false;
                            int checked = 0;
                            for (AbstractInsnNode insn : mn.instructions) {
                                if (insn instanceof FieldInsnNode fi && fi.owner.equals("net/minecraft/client/Minecraft") && fi.name.equals("player")) {
                                    already = true;
                                    break;
                                }
                                if (++checked > 10) break;
                            }
                            if (!already) {
                                InsnList prefix = new InsnList();
                                LabelNode cont = new LabelNode();
                                prefix.add(new MethodInsnNode(Opcodes.INVOKESTATIC,
                                    "net/minecraft/client/Minecraft", "getInstance", "()Lnet/minecraft/client/Minecraft;", false));
                                prefix.add(new FieldInsnNode(Opcodes.GETFIELD,
                                    "net/minecraft/client/Minecraft", "player", "Lnet/minecraft/client/player/LocalPlayer;"));
                                prefix.add(new JumpInsnNode(Opcodes.IFNONNULL, cont));
                                prefix.add(new InsnNode(Opcodes.RETURN));
                                prefix.add(cont);
                                prefix.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
                                mn.instructions.insert(prefix);
                                goetyChanged = true;
                            }
                        }
                    }
                    if (goetyChanged) {
                        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
                        cn.accept(cw);
                        bytes = cw.toByteArray();
                        anyChanged = true;
                    }
                }
                if (name.equals("ttv/migami/jeg/client/GunClientEvents.class")) {
                    ClassReader cr = new ClassReader(bytes);
                    ClassNode cn = new ClassNode();
                    cr.accept(cn, 0);
                    boolean jegChanged = false;
                    for (MethodNode mn : cn.methods) {
                        if (mn.name.equals("flushRenderQueue") && mn.desc.equals("()V") && mn.instructions.size() > 2) {
                            mn.instructions.clear();
                            mn.tryCatchBlocks.clear();
                            mn.localVariables = null;
                            mn.instructions.add(new InsnNode(Opcodes.RETURN));
                            jegChanged = true;
                        }
                    }
                    if (jegChanged) {
                        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
                        cn.accept(cw);
                        bytes = cw.toByteArray();
                        anyChanged = true;
                    }
                }
                zos.putNextEntry(new ZipEntry(name));
                zos.write(bytes);
                zos.closeEntry();
            }
        }
        if (anyChanged) {
            Files.move(tmp, jarPath, StandardCopyOption.REPLACE_EXISTING);
            System.out.printf("Patched %s: apiClasses=%d factoryRewrites=%d ebsScoped=%d arsReplaced=%d%n",
                fname, apiClasses, factoryRewrites, ebsScoped, arsReplaced);
        } else {
            Files.deleteIfExists(tmp);
        }
    }
}
"""

IGNORED_DATAGEN_CLASSES = {
    "net/neoforged/neoforge/data/event/PackGenerator",
    "net/neoforged/neoforge/data/event/PackGenerator$DataProviderFromOutput",
    "net/neoforged/neoforge/data/event/PackGenerator$DataProviderFromOutputLookup",
}


def find_neoforge_jar(explicit_jar: str | None) -> Path | None:
    if explicit_jar:
        p = Path(explicit_jar)
        return p if p.is_file() else None
    repo_root = Path(__file__).resolve().parents[2]
    candidates = [repo_root / "_client" / "libraries" / "net" / "neoforged" / "neoforge"]
    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        candidates.append(Path(local_app_data) / "OalgoCraft" / "_client" / "libraries" / "net" / "neoforged" / "neoforge")
    for base in candidates:
        if base.is_dir():
            matches = sorted(base.rglob("neoforge-26.4*-universal.jar"))
            if matches:
                return matches[-1]
    return None


def extract_class_refs(class_bytes: bytes) -> list[str]:
    pos = 8
    cp_count = struct.unpack_from(">H", class_bytes, pos)[0]
    pos += 2
    utf8: dict[int, str] = {}
    class_idx: list[int] = []
    i = 1
    while i < cp_count:
        tag = class_bytes[pos]
        pos += 1
        if tag == 1:
            ln = struct.unpack_from(">H", class_bytes, pos)[0]
            pos += 2
            utf8[i] = class_bytes[pos : pos + ln].decode("utf-8", errors="replace")
            pos += ln
        elif tag in (3, 4):
            pos += 4
        elif tag in (5, 6):
            pos += 8
            i += 1
        elif tag == 7:
            class_idx.append(struct.unpack_from(">H", class_bytes, pos)[0])
            pos += 2
        elif tag in (8, 16, 19, 20):
            pos += 2
        elif tag in (9, 10, 11, 12, 17, 18):
            pos += 4
        elif tag == 15:
            pos += 3
        else:
            break
        i += 1
    return [utf8[idx] for idx in class_idx if idx in utf8]


def run_asm_tool(mode: str, jars: list[Path], asm_dir: str | None) -> int:
    asm_jars = find_asm_jars(asm_dir)
    if not asm_jars:
        print("ERROR: OW2 ASM jars not found. Pass --asm-dir pointing to libraries/org/ow2/asm.", file=sys.stderr)
        return 2
    cp = os.pathsep.join(asm_jars)
    with tempfile.TemporaryDirectory(prefix="nf26432_") as tmp:
        src = Path(tmp) / "NeoForge26432Patcher.java"
        src.write_text(JAVA_PATCHER_SOURCE, encoding="utf-8")
        res = subprocess.run(["javac", "-cp", cp, str(src)], capture_output=True, text=True)
        if res.returncode != 0:
            print(res.stdout, res.stderr, file=sys.stderr)
            return res.returncode
        run_cp = cp + os.pathsep + tmp
        cmd = ["java", "-cp", run_cp, "NeoForge26432Patcher", mode] + [str(j) for j in jars]
        return subprocess.run(cmd).returncode


def collect_jars(paths: list[str]) -> list[Path]:
    jars: list[Path] = []
    for raw in paths:
        p = Path(raw)
        if p.is_dir():
            jars.extend(sorted(p.glob("*.jar")))
        elif p.is_file() and p.suffix.lower() == ".jar":
            jars.append(p)
    return jars


def check_mods(mods_dir: Path, nf_jar: Path | None, asm_dir: str | None) -> int:
    jars = sorted(mods_dir.glob("*.jar"))
    problems = 0

    # 1. Cross-jar duplicate modIds
    mod_map: dict[str, list[str]] = {}
    for jp in jars:
        ids_in_jar: set[str] = set()
        try:
            with zipfile.ZipFile(jp) as z:
                names = set(z.namelist())
                for meta in ("META-INF/neoforge.mods.toml", "META-INF/mods.toml"):
                    if meta in names:
                        data = tomllib.loads(z.read(meta).decode("utf-8", errors="ignore"))
                        for m in data.get("mods", []):
                            if "modId" in m:
                                ids_in_jar.add(m["modId"])
        except Exception as exc:
            print(f"ZIP_ERR: {jp.name}: {exc}")
            problems += 1
        for mid in ids_in_jar:
            mod_map.setdefault(mid, []).append(jp.name)

    dups = {k: v for k, v in mod_map.items() if len(v) > 1}
    if dups:
        for mid, fns in sorted(dups.items()):
            print(f"DUPLICATE_MODID: {mid} -> {fns}")
        problems += len(dups)

    # 2. Missing net/neoforged/neoforge/* classes
    if nf_jar and nf_jar.is_file():
        with zipfile.ZipFile(nf_jar) as z:
            known_nf = {n[:-6] for n in z.namelist() if n.endswith(".class")}
        for jp in jars:
            missing: set[str] = set()
            with zipfile.ZipFile(jp) as z:
                for n in z.namelist():
                    if n.endswith(".class"):
                        for ref in extract_class_refs(z.read(n)):
                            if ref.startswith("net/neoforged/neoforge/") and ref not in known_nf and ref not in IGNORED_DATAGEN_CLASSES:
                                missing.add(ref)
            if missing:
                print(f"MISSING_NEOFORGE_API: {jp.name} -> {sorted(missing)}")
                problems += len(missing)
    else:
        print("WARN: NeoForge universal jar not found; skipping NeoForge API reference scan.")

    # 3. Unscoped @EventBusSubscriber in merged jars & Ars Nouveau KeyHandler static MINECRAFT
    if find_asm_jars(asm_dir):
        rc = run_asm_tool("check", jars, asm_dir)
        if rc != 0:
            problems += 1
    else:
        print("WARN: OW2 ASM jars not found; skipping ASM @EventBusSubscriber/KeyHandler check.")

    print(f"Checked {len(jars)} jars in {mods_dir}: {problems} problem(s).")
    return 1 if problems else 0


def patch_jar_resources(jars: list[Path]) -> None:
    import json

    stale_kjs = {
        "com.glodblock.github.extendedae.xmod.kjs.KJSPlugin",
        "com.tom.createores.kubejs.KubeJSExcavation",
        "dev.latvian.mods.kubejs.integration.architectury.ArchitecturyIntegration",
    }
    for jp in jars:
        tmp = jp.with_suffix(".jar.res.tmp")
        changed = False
        with zipfile.ZipFile(jp, "r") as zin, zipfile.ZipFile(tmp, "w") as zout:
            for info in zin.infolist():
                data = zin.read(info.filename)
                if info.filename == "supplementaries.mixins.json":
                    obj = json.loads(data.decode("utf-8"))
                    client = obj.get("client", [])
                    if "compat.CompatIFMapTextureMixin2" in client:
                        client.remove("compat.CompatIFMapTextureMixin2")
                        data = (json.dumps(obj, indent=2) + "\n").encode("utf-8")
                        changed = True
                elif info.filename == "assets/supplementaries/textures/block/redstone_lantern.png.mcmeta":
                    obj = json.loads(data.decode("utf-8"))
                    anim = obj.get("animation", {})
                    local_chg = False
                    for k in ("height", "width"):
                        if isinstance(anim.get(k), int) and anim[k] <= 0:
                            del anim[k]
                            local_chg = True
                    if isinstance(anim.get("frames"), list) and len(anim["frames"]) == 0:
                        del anim["frames"]
                        local_chg = True
                    if local_chg:
                        data = (json.dumps(obj, indent=2) + "\n").encode("utf-8")
                        changed = True
                elif info.filename == "kubejs.plugins.txt":
                    lines = data.decode("utf-8", errors="replace").splitlines()
                    kept = [l for l in lines if not any(s in l for s in stale_kjs)]
                    if len(kept) != len(lines):
                        changed = True
                        if not any(l.strip() for l in kept):
                            continue
                        data = ("\n".join(kept) + "\n").encode("utf-8")
                zi = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                zi.compress_type = info.compress_type
                zi.external_attr = info.external_attr
                zout.writestr(zi, data)
        if changed:
            os.replace(tmp, jp)
            print(f"Patched resources in {jp.name}")
        else:
            tmp.unlink(missing_ok=True)


def main() -> int:
    parser = argparse.ArgumentParser(description="NeoForge 26.4.0.32-beta mod compatibility patcher and verifier.")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--apply", nargs="+", metavar="PATH", help="Mod jar(s) or mods/ directory to patch in place.")
    group.add_argument("--check", metavar="MODS_DIR", help="Verify a mods/ directory for 26.4.0.32-beta compatibility.")
    parser.add_argument("--asm-dir", help="Directory containing OW2 ASM 9.x jars.")
    parser.add_argument("--neoforge-jar", help="Path to neoforge-26.4*-universal.jar for --check.")
    args = parser.parse_args()

    if args.apply:
        jars = collect_jars(args.apply)
        if not jars:
            print("No .jar files found.", file=sys.stderr)
            return 1
        rc = run_asm_tool("apply", jars, args.asm_dir)
        if rc == 0:
            patch_jar_resources(jars)
        return rc

    mods_dir = Path(args.check)
    if not mods_dir.is_dir():
        print(f"Directory not found: {mods_dir}", file=sys.stderr)
        return 1
    return check_mods(mods_dir, find_neoforge_jar(args.neoforge_jar), args.asm_dir)


if __name__ == "__main__":
    sys.exit(main())
