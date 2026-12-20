#!/usr/bin/env python3
"""
p3c MC 26.4 compatibility patcher for mekanism-ad-astra-ores-neoforge-1.21.1-1.1.0.jar
(CC-BY-NC-SA-4.0).

Changes (idempotent, OW2 ASM 9.x, CheckClassAdapter + BasicVerifier clean):
  - Strips the 14 datagen/*.class files (DataGenerators @EventBusSubscriber targets
    abstract GatherDataEvent on MC 26.4 / NeoForge 26.4.0.32-beta dedicated servers).
  - Remaps net/minecraft/resources/ResourceLocation -> Identifier across the 3 runtime
    classes (Consts, ForgeMod, OreRegister).
  - Injects BlockBehaviour$Properties.setId(...) and Item$Properties.setId(...).useBlockDescriptionPrefix().
  - Generates 16/16 MC 26.4 client item model definitions (assets/mekanismaaa/items/<ore>.json).
  - Bumps META-INF/neoforge.mods.toml ranges to minecraft/neoforge [26.4,) and mekanism [10.7,).
  - Updates mekanismaaa.mixins.json compatibilityLevel to JAVA_21.
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

DEFAULT_ASM_DIRS = [
    os.path.join(os.environ.get("LOCALAPPDATA", ""), "OalgoCraft", "_client", "libraries", "org", "ow2", "asm"),
]

MARKER_ENTRY = "META-INF/oalgo-p3c-mekaaa-26.4.marker"


def find_asm_jars() -> list[str]:
    jars: list[str] = []
    for d in DEFAULT_ASM_DIRS:
        p = Path(d)
        if p.is_dir():
            jars.extend(str(j) for j in sorted(p.rglob("*.jar")))
    if not jars:
        raise FileNotFoundError("Could not locate OW2 ASM jars under %LOCALAPPDATA%/OalgoCraft/_client/libraries/org/ow2/asm")
    return jars


def find_jdk() -> tuple[str, str]:
    javac = shutil.which("javac")
    java = shutil.which("java")
    if javac and java:
        return javac, java
    for root in (Path(r"C:\Program Files\Eclipse Adoptium"), Path(r"C:\Program Files\Java")):
        if root.is_dir():
            for bin_dir in sorted(root.glob("jdk-25*/bin"), reverse=True):
                jc = bin_dir / "javac.exe"
                jv = bin_dir / "java.exe"
                if jc.is_file() and jv.is_file():
                    return str(jc), str(jv)
    raise FileNotFoundError("JDK 25 javac/java not found")


def is_patched(jar: Path) -> bool:
    with zipfile.ZipFile(jar, "r") as zf:
        return MARKER_ENTRY in zf.namelist()


def main() -> int:
    ap = argparse.ArgumentParser(description="Patch mekanism-ad-astra-ores for MC 26.4.")
    ap.add_argument("input_jar", type=Path)
    ap.add_argument("output_jar", type=Path, nargs="?")
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--apply", action="store_true")
    args = ap.parse_args()

    src = args.input_jar.resolve()
    dst = (args.output_jar or args.input_jar).resolve()
    if not src.is_file():
        print(f"MISSING_INPUT: {src}", file=sys.stderr)
        return 2

    already = is_patched(src)
    if args.check:
        print("PATCHED" if already else "UNPATCHED")
        return 0 if already else 1

    if already and src == dst:
        print("ALREADY_PATCHED")
        return 0

    asm_jars = find_asm_jars()
    javac, java = find_jdk()
    sep = ";" if os.name == "nt" else ":"
    cp = sep.join(asm_jars)
    with tempfile.TemporaryDirectory(prefix="oalgo_mekaaa_") as td:
        tdir = Path(td)
        src_file = tdir / "PatchMekAaa.java"
        src_file.write_text(JAVA_SRC, encoding="utf-8")
        r = subprocess.run([javac, "-cp", cp, "-d", str(tdir), str(src_file)], capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError(f"javac failed:\n{r.stderr}")
        raw_out = tdir / "out.jar"
        r2 = subprocess.run([java, "-cp", f"{cp}{sep}{tdir}", "PatchMekAaa", str(src), str(raw_out)], capture_output=True, text=True)
        if r2.returncode != 0:
            raise RuntimeError(f"PatchMekAaa failed:\n{r2.stdout}\n{r2.stderr}")
        tmp = dst.with_suffix(dst.suffix + ".tmp")
        with zipfile.ZipFile(raw_out, "r") as zin, zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zout:
            for info in zin.infolist():
                if info.filename == MARKER_ENTRY:
                    continue
                zout.writestr(info, zin.read(info.filename))
            zout.writestr(MARKER_ENTRY, b"p3c-mekaaa-26.4\n")
        shutil.move(str(tmp), str(dst))
        print(r2.stdout.strip())
    return 0


JAVA_SRC = r"""import java.io.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;
import org.objectweb.asm.*;
import org.objectweb.asm.commons.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchMekAaa {
    private static final String OLD_RL = "net/minecraft/resources/ResourceLocation";
    private static final String NEW_ID = "net/minecraft/resources/Identifier";

    private static final String[] ORE_IDS = {
        "glacio_fluorite_ore", "glacio_lead_ore", "glacio_osmium_ore", "glacio_tin_ore", "glacio_uranium_ore",
        "mars_fluorite_ore", "mars_tin_ore", "mars_uranium_ore",
        "mercury_lead_ore", "mercury_osmium_ore", "mercury_uranium_ore",
        "moon_osmium_ore", "moon_tin_ore",
        "venus_fluorite_ore", "venus_lead_ore", "venus_uranium_ore"
    };

    private static byte[] remapClass(byte[] in, boolean isOreRegister) {
        ClassReader cr = new ClassReader(in);
        ClassNode cn = new ClassNode();
        Remapper remapper = new SimpleRemapper(OLD_RL, NEW_ID);
        cr.accept(new ClassRemapper(cn, remapper), 0);

        if (isOreRegister) {
            for (MethodNode mn : cn.methods) {
                if (mn.name.equals("lambda$static$0") && mn.desc.equals("(Ljava/util/Map$Entry;)Lnet/minecraft/world/level/block/Block;")) {
                    // Replace:
                    //   BlockBehaviour$Properties.ofFullCopy(block)
                    // with:
                    //   BlockBehaviour$Properties.ofFullCopy(block).setId(ResourceKey.create(Registries.BLOCK, (Identifier) entry.getKey()))
                    boolean patched = false;
                    for (AbstractInsnNode insn : mn.instructions.toArray()) {
                        if (insn instanceof MethodInsnNode mi
                                && mi.owner.equals("net/minecraft/world/level/block/state/BlockBehaviour$Properties")
                                && mi.name.equals("ofFullCopy")) {
                            InsnList extra = new InsnList();
                            extra.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/core/registries/Registries", "BLOCK", "Lnet/minecraft/resources/ResourceKey;"));
                            extra.add(new VarInsnNode(Opcodes.ALOAD, 0));
                            extra.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map$Entry", "getKey", "()Ljava/lang/Object;", true));
                            extra.add(new TypeInsnNode(Opcodes.CHECKCAST, NEW_ID));
                            extra.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/resources/ResourceKey", "create", "(Lnet/minecraft/resources/ResourceKey;Lnet/minecraft/resources/Identifier;)Lnet/minecraft/resources/ResourceKey;", false));
                            extra.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/state/BlockBehaviour$Properties", "setId", "(Lnet/minecraft/resources/ResourceKey;)Lnet/minecraft/world/level/block/state/BlockBehaviour$Properties;", false));
                            mn.instructions.insert(mi, extra);
                            patched = true;
                            break;
                        }
                    }
                    if (!patched) throw new IllegalStateException("Could not patch lambda$static$0");
                } else if (mn.name.equals("lambda$static$2") && mn.desc.equals("(Ljava/util/Map$Entry;)Lnet/minecraft/world/item/BlockItem;")) {
                    // Replace:
                    //   new Item$Properties()
                    // with:
                    //   new Item$Properties().setId(ResourceKey.create(Registries.ITEM, (Identifier) entry.getKey())).useBlockDescriptionPrefix()
                    boolean patched = false;
                    for (AbstractInsnNode insn : mn.instructions.toArray()) {
                        if (insn instanceof MethodInsnNode mi
                                && mi.owner.equals("net/minecraft/world/item/Item$Properties")
                                && mi.name.equals("<init>")
                                && mi.desc.equals("()V")) {
                            InsnList extra = new InsnList();
                            extra.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/core/registries/Registries", "ITEM", "Lnet/minecraft/resources/ResourceKey;"));
                            extra.add(new VarInsnNode(Opcodes.ALOAD, 0));
                            extra.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map$Entry", "getKey", "()Ljava/lang/Object;", true));
                            extra.add(new TypeInsnNode(Opcodes.CHECKCAST, NEW_ID));
                            extra.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/resources/ResourceKey", "create", "(Lnet/minecraft/resources/ResourceKey;Lnet/minecraft/resources/Identifier;)Lnet/minecraft/resources/ResourceKey;", false));
                            extra.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/Item$Properties", "setId", "(Lnet/minecraft/resources/ResourceKey;)Lnet/minecraft/world/item/Item$Properties;", false));
                            extra.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/Item$Properties", "useBlockDescriptionPrefix", "()Lnet/minecraft/world/item/Item$Properties;", false));
                            mn.instructions.insert(mi, extra);
                            patched = true;
                            break;
                        }
                    }
                    if (!patched) throw new IllegalStateException("Could not patch lambda$static$2");
                }
            }
        }

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();

        // Verify with CheckClassAdapter + BasicVerifier
        ClassReader vcr = new ClassReader(out);
        ClassNode vcn = new ClassNode();
        vcr.accept(new CheckClassAdapter(vcn, true), 0);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : vcn.methods) {
            try {
                analyzer.analyze(vcn.name, mn);
            } catch (AnalyzerException e) {
                throw new IllegalStateException("Verification failed in " + vcn.name + "." + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
        return out;
    }

    public static void main(String[] args) throws Exception {
        Path src = Path.of(args[0]);
        Path dst = Path.of(args[1]);
        Set<String> seen = new HashSet<>();

        try (ZipFile zf = new ZipFile(src.toFile());
             ZipOutputStream zos = new ZipOutputStream(Files.newOutputStream(dst))) {
            Enumeration<? extends ZipEntry> en = zf.entries();
            while (en.hasMoreElements()) {
                ZipEntry e = en.nextElement();
                String name = e.getName();
                if (!seen.add(name)) continue;
                byte[] data;
                try (InputStream is = zf.getInputStream(e)) {
                    data = is.readAllBytes();
                }

                if (name.startsWith("com/liberty/mekanism/addon/adastra/datagen/")) continue;
                if (name.equals("com/liberty/mekanism/addon/adastra/Consts.class")
                        || name.equals("com/liberty/mekanism/addon/adastra/ForgeMod.class")) {
                    data = remapClass(data, false);
                } else if (name.equals("com/liberty/mekanism/addon/adastra/OreRegister.class")) {
                    data = remapClass(data, true);
                } else if (name.equals("META-INF/neoforge.mods.toml")) {
                    String s = new String(data, StandardCharsets.UTF_8)
                            .replace("versionRange = \"[21.1,)\"", "versionRange = \"[26.4,)\"")
                            .replace("versionRange = \"[1.21.1,)\"", "versionRange = \"[26.4,)\"")
                            .replace("versionRange = \"[10.7.15.81,)\"", "versionRange = \"[10.7,)\"");
                    data = s.getBytes(StandardCharsets.UTF_8);
                } else if (name.equals("mekanismaaa.mixins.json")) {
                    String s = new String(data, StandardCharsets.UTF_8)
                            .replace("\"JAVA_17\"", "\"JAVA_21\"");
                    data = s.getBytes(StandardCharsets.UTF_8);
                } else if (name.startsWith("data/mekanismaaa/worldgen/configured_feature/") && name.endsWith(".json")) {
                    // Check if any changes needed (leave intact for now)
                }

                ZipEntry outE = new ZipEntry(name);
                zos.putNextEntry(outE);
                zos.write(data);
                zos.closeEntry();
            }

            // Add MC 26.4 client item model definitions (assets/mekanismaaa/items/<id>.json)
            for (String id : ORE_IDS) {
                String path = "assets/mekanismaaa/items/" + id + ".json";
                if (seen.add(path)) {
                    String json = "{\n  \"model\": {\n    \"type\": \"minecraft:model\",\n    \"model\": \"mekanismaaa:block/" + id + "\"\n  }\n}\n";
                    ZipEntry outE = new ZipEntry(path);
                    zos.putNextEntry(outE);
                    zos.write(json.getBytes(StandardCharsets.UTF_8));
                    zos.closeEntry();
                }
            }
        }
        System.out.println("PATCH_MEK_AAA_OK -> " + dst + " (" + Files.size(dst) + " B)");
    }
}
"""

if __name__ == "__main__":
    raise SystemExit(main())
