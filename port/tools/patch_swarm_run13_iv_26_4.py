#!/usr/bin/env python3
"""Swarm Run 13 (MC 26.4 / NeoForge 26.4.0.32-beta) Immersive Vehicles N26 patcher.

Deterministic, idempotent --apply / --check script covering ONLY:
  mods/Immersive-Vehicles-26.4-24.0.0.jar

Root cause (N26):
  InterfaceLoader.init (pc 946-982) populates BuilderEntityExisting.entityMap by
  iterating PackParser.getAllPackItems() and calling IItemEntityProvider.registerEntities.
  All 3 built-in AEntityB_Existing factories in Immersive Vehicles are registered
  only if a pack item of that subtype happens to be installed:
    - AItemPart   -> "EntityPlacedPart"
    - ItemPartGun -> "EntityPlayerGun" (plus super)
    - ItemVehicle -> "EntityVehicleF_Physics"
  Without an Immersive Vehicles gun content pack, PackParser.getAllPackItems() has
  zero ItemPartGun instances, so "EntityPlayerGun" is never registered in entityMap.
  However, WrapperWorld.onIVWorldTickPre (pc 340-378) unconditionally spawns
  new EntityPlayerGun(world, player, null) 60 ticks after every player joins and
  replicates the BuilderEntityExisting (entityid="EntityPlayerGun") to the client,
  where BuilderEntityExisting.baseTick() fails entityMap.get("EntityPlayerGun"),
  logs "MTSERROR: No entity factory found for id 'EntityPlayerGun' on builder.
  Did a pack change?", and discards it.

Fix (1 class; WrapperWorld, InterfaceSound, WrapperPlayer, WrapperEntity, and
InterfaceLoader untouched):
- mcinterface261/BuilderEntityExisting.class:
  * Call private static oalgo$registerBuiltinFactories() at the end of <clinit>
    to pre-populate entityMap with all 3 built-in IItemEntityFactory entries
    ("EntityPlayerGun", "EntityPlacedPart", "EntityVehicleF_Physics") via
    LambdaMetafactory invoking private static oalgo$create{PlayerGun,PlacedPart,Vehicle}.
  * Exact same factory lambdas as ItemPartGun/AItemPart/ItemVehicle; if a content
    pack is present, InterfaceLoader.init still runs registerEntities() cleanly.

Usage:
  python port/tools/patch_swarm_run13_iv_26_4.py --apply <mods_dir_or_jar>... [--asm-dir <path>]
  python port/tools/patch_swarm_run13_iv_26_4.py --check <mods_dir_or_jar>... [--asm-dir <path>]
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

from jar_tools import is_signature_entry

IV_JAR = "Immersive-Vehicles-26.4-24.0.0.jar"
TARGET_JARS = (IV_JAR,)
TARGET_SET = set(TARGET_JARS)

JAVA_PATCHER_SOURCE = r"""
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.nio.file.AtomicMoveNotSupportedException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardCopyOption;
import java.util.ArrayList;
import java.util.Enumeration;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.regex.Pattern;
import java.util.zip.CRC32;
import java.util.zip.ZipEntry;
import java.util.zip.ZipFile;
import java.util.zip.ZipOutputStream;

import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Handle;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.Type;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FieldInsnNode;
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.InsnNode;
import org.objectweb.asm.tree.InvokeDynamicInsnNode;
import org.objectweb.asm.tree.LdcInsnNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.TypeInsnNode;
import org.objectweb.asm.tree.VarInsnNode;
import org.objectweb.asm.util.CheckClassAdapter;

public final class SwarmRun13IvPatcher {
    private static final String IV_JAR = "Immersive-Vehicles-26.4-24.0.0.jar";

    private static final String OWNER = "mcinterface261/BuilderEntityExisting";
    private static final String ENTRY = OWNER + ".class";

    private static final String AWRAPPER_WORLD = "minecrafttransportsimulator/mcinterface/AWrapperWorld";
    private static final String IWRAPPER_PLAYER = "minecrafttransportsimulator/mcinterface/IWrapperPlayer";
    private static final String IWRAPPER_NBT = "minecrafttransportsimulator/mcinterface/IWrapperNBT";
    private static final String AENTITY_EXISTING = "minecrafttransportsimulator/entities/components/AEntityB_Existing";
    private static final String ITEM_VEHICLE = "minecrafttransportsimulator/items/instances/ItemVehicle";
    private static final String FACTORY_IFACE =
        "minecrafttransportsimulator/items/components/IItemEntityProvider$IItemEntityFactory";

    private static final String ENTITY_PLAYER_GUN = "minecrafttransportsimulator/entities/instances/EntityPlayerGun";
    private static final String ENTITY_PLACED_PART = "minecrafttransportsimulator/entities/instances/EntityPlacedPart";
    private static final String ENTITY_VEHICLE = "minecrafttransportsimulator/entities/instances/EntityVehicleF_Physics";

    private static final String SAM_DESC =
        "(L" + AWRAPPER_WORLD + ";L" + IWRAPPER_NBT + ";)L" + AENTITY_EXISTING + ";";
    private static final String INDY_DESC = "()L" + FACTORY_IFACE + ";";
    private static final String METAFACTORY_DESC =
        "(Ljava/lang/invoke/MethodHandles$Lookup;Ljava/lang/String;Ljava/lang/invoke/MethodType;"
            + "Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodHandle;Ljava/lang/invoke/MethodType;)"
            + "Ljava/lang/invoke/CallSite;";

    private static final String REGISTER_HELPER = "oalgo$registerBuiltinFactories";
    private static final String CREATE_PLAYER_GUN = "oalgo$createPlayerGun";
    private static final String CREATE_PLACED_PART = "oalgo$createPlacedPart";
    private static final String CREATE_VEHICLE = "oalgo$createVehicle";

    private static final Pattern DIGEST_LINE =
        Pattern.compile("^(SHA-256|SHA-384|SHA-512|SHA1|MD5)-Digest:.*", Pattern.CASE_INSENSITIVE);

    public static void main(String[] args) throws Exception {
        if (args.length < 2) {
            System.err.println("Usage: SwarmRun13IvPatcher <apply|check> <jar>...");
            System.exit(2);
        }
        String mode = args[0];
        if (!"apply".equals(mode) && !"check".equals(mode)) {
            System.err.println("Invalid mode: " + mode);
            System.exit(2);
        }
        boolean apply = "apply".equals(mode);
        int problems = 0;

        for (int i = 1; i < args.length; i++) {
            Path jarPath = Path.of(args[i]);
            String jarName = jarPath.getFileName().toString();
            if (IV_JAR.equals(jarName)) {
                problems += processJar(jarPath, jarName, apply);
            }
        }
        if (problems > 0) {
            System.exit(1);
        }
    }

    private static int processJar(Path jarPath, String jarName, boolean apply) throws IOException {
        Map<String, byte[]> replacements = new LinkedHashMap<>();
        boolean hasSignatures = false;
        int problems = 0;

        try (ZipFile zf = new ZipFile(jarPath.toFile(), StandardCharsets.UTF_8)) {
            Enumeration<? extends ZipEntry> entries = zf.entries();
            while (entries.hasMoreElements()) {
                if (isSignatureEntry(entries.nextElement().getName())) {
                    hasSignatures = true;
                }
            }
            ZipEntry ze = zf.getEntry(ENTRY);
            if (ze == null) {
                System.err.println("MISSING_CLASS: " + jarName + " :: " + ENTRY);
                return 1;
            }
            byte[] orig = readEntry(zf, ze);
            try {
                byte[] updated = patchBuilderEntityExisting(orig);
                if (updated != null) {
                    if (apply) {
                        verifyClassStructure(updated, jarName + " :: " + ENTRY);
                        replacements.put(ENTRY, updated);
                    } else {
                        System.err.println("UNPATCHED_CLASS: " + jarName + " :: " + ENTRY);
                        problems++;
                    }
                } else if (!apply) {
                    verifyClassStructure(orig, jarName + " :: " + ENTRY);
                }
            } catch (RuntimeException ex) {
                System.err.println("PATCH_ERROR: " + jarName + " :: " + ENTRY + " -> " + ex.getMessage());
                problems++;
            }
        }

        if (!apply || (replacements.isEmpty() && !hasSignatures)) {
            return problems;
        }

        Path tmp = jarPath.resolveSibling(jarPath.getFileName().toString() + ".swarmrun13iv.tmp");
        try {
            try (ZipFile zf = new ZipFile(jarPath.toFile(), StandardCharsets.UTF_8);
                 ZipOutputStream zos = new ZipOutputStream(Files.newOutputStream(tmp), StandardCharsets.UTF_8)) {
                Enumeration<? extends ZipEntry> entries = zf.entries();
                while (entries.hasMoreElements()) {
                    ZipEntry in = entries.nextElement();
                    String name = in.getName();
                    if (isSignatureEntry(name)) {
                        continue;
                    }
                    byte[] data = replacements.get(name);
                    if (data == null) {
                        data = readEntry(zf, in);
                    }
                    if (hasSignatures && "META-INF/MANIFEST.MF".equals(name)) {
                        data = stripManifestDigests(data);
                    }
                    writeEntry(zos, in, data, in.getMethod() == ZipEntry.STORED);
                }
            }
            moveReplace(tmp, jarPath);
            System.out.println("ASM-patched " + jarName + " (" + String.join(", ", replacements.keySet()) + ")");
        } finally {
            Files.deleteIfExists(tmp);
        }
        return problems;
    }

    private static byte[] patchBuilderEntityExisting(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);
        boolean changed = false;

        MethodNode clinit = findMethod(cn, "<clinit>", "()V");
        if (clinit == null) {
            throw new IllegalStateException("Missing BuilderEntityExisting.<clinit>");
        }
        List<AbstractInsnNode> ops = realInsns(clinit.instructions);
        boolean clinitPatched = false;
        AbstractInsnNode putStaticNode = null;
        for (int i = 0; i < ops.size(); i++) {
            AbstractInsnNode n = ops.get(i);
            if (isMethod(n, Opcodes.INVOKESTATIC, OWNER, REGISTER_HELPER, "()V")) {
                clinitPatched = true;
                break;
            }
            if (n instanceof FieldInsnNode fi
                    && fi.getOpcode() == Opcodes.PUTSTATIC
                    && OWNER.equals(fi.owner)
                    && "entityMap".equals(fi.name)
                    && "Ljava/util/Map;".equals(fi.desc)) {
                putStaticNode = n;
            }
        }
        if (!clinitPatched) {
            if (putStaticNode == null) {
                throw new IllegalStateException("Missing entityMap putstatic in BuilderEntityExisting.<clinit>");
            }
            clinit.instructions.insert(
                putStaticNode,
                new MethodInsnNode(Opcodes.INVOKESTATIC, OWNER, REGISTER_HELPER, "()V", false));
            changed = true;
        }

        if (findMethod(cn, CREATE_PLAYER_GUN, SAM_DESC) == null) {
            cn.methods.add(buildSimpleEntityFactory(CREATE_PLAYER_GUN, ENTITY_PLAYER_GUN));
            changed = true;
        }
        if (findMethod(cn, CREATE_PLACED_PART, SAM_DESC) == null) {
            cn.methods.add(buildSimpleEntityFactory(CREATE_PLACED_PART, ENTITY_PLACED_PART));
            changed = true;
        }
        if (findMethod(cn, CREATE_VEHICLE, SAM_DESC) == null) {
            cn.methods.add(buildVehicleFactory());
            changed = true;
        }
        if (findMethod(cn, REGISTER_HELPER, "()V") == null) {
            cn.methods.add(buildRegisterHelper());
            changed = true;
        }

        if (!changed) {
            return null;
        }
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    private static MethodNode buildSimpleEntityFactory(String helperName, String entityInternal) {
        MethodNode mn = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, helperName, SAM_DESC, null, null);
        mn.instructions.add(new TypeInsnNode(Opcodes.NEW, entityInternal));
        mn.instructions.add(new InsnNode(Opcodes.DUP));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new MethodInsnNode(
            Opcodes.INVOKESPECIAL,
            entityInternal,
            "<init>",
            "(L" + AWRAPPER_WORLD + ";L" + IWRAPPER_PLAYER + ";L" + IWRAPPER_NBT + ";)V",
            false));
        mn.instructions.add(new InsnNode(Opcodes.ARETURN));
        mn.maxStack = 5;
        mn.maxLocals = 2;
        return mn;
    }

    private static MethodNode buildVehicleFactory() {
        MethodNode mn = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, CREATE_VEHICLE, SAM_DESC, null, null);
        mn.instructions.add(new TypeInsnNode(Opcodes.NEW, ENTITY_VEHICLE));
        mn.instructions.add(new InsnNode(Opcodes.DUP));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new MethodInsnNode(
            Opcodes.INVOKEINTERFACE,
            IWRAPPER_NBT,
            "getPackItem",
            "()Lminecrafttransportsimulator/items/components/AItemPack;",
            true));
        mn.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, ITEM_VEHICLE));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new MethodInsnNode(
            Opcodes.INVOKESPECIAL,
            ENTITY_VEHICLE,
            "<init>",
            "(L" + AWRAPPER_WORLD + ";L" + IWRAPPER_PLAYER + ";L" + ITEM_VEHICLE + ";L" + IWRAPPER_NBT + ";)V",
            false));
        mn.instructions.add(new InsnNode(Opcodes.ARETURN));
        mn.maxStack = 6;
        mn.maxLocals = 2;
        return mn;
    }

    private static MethodNode buildRegisterHelper() {
        MethodNode mn = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, REGISTER_HELPER, "()V", null, null);
        Handle bsm = new Handle(
            Opcodes.H_INVOKESTATIC, "java/lang/invoke/LambdaMetafactory", "metafactory", METAFACTORY_DESC, false);
        Type samType = Type.getMethodType(SAM_DESC);

        String[][] entries = new String[][] {
            {"EntityPlayerGun", CREATE_PLAYER_GUN},
            {"EntityPlacedPart", CREATE_PLACED_PART},
            {"EntityVehicleF_Physics", CREATE_VEHICLE},
        };
        for (String[] e : entries) {
            Handle impl = new Handle(Opcodes.H_INVOKESTATIC, OWNER, e[1], SAM_DESC, false);
            mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, OWNER, "entityMap", "Ljava/util/Map;"));
            mn.instructions.add(new LdcInsnNode(e[0]));
            mn.instructions.add(new InvokeDynamicInsnNode(
                "restoreEntityFromData", INDY_DESC, bsm, samType, impl, samType));
            mn.instructions.add(new MethodInsnNode(
                Opcodes.INVOKEINTERFACE,
                "java/util/Map",
                "put",
                "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;",
                true));
            mn.instructions.add(new InsnNode(Opcodes.POP));
        }
        mn.instructions.add(new InsnNode(Opcodes.RETURN));
        mn.maxStack = 3;
        mn.maxLocals = 0;
        return mn;
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) {
                return mn;
            }
        }
        return null;
    }

    private static boolean isMethod(AbstractInsnNode n, int opcode, String owner, String name, String desc) {
        return n instanceof MethodInsnNode m
            && m.getOpcode() == opcode
            && owner.equals(m.owner)
            && name.equals(m.name)
            && desc.equals(m.desc);
    }

    private static List<AbstractInsnNode> realInsns(InsnList list) {
        List<AbstractInsnNode> out = new ArrayList<>();
        for (AbstractInsnNode n = list.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() >= 0) {
                out.add(n);
            }
        }
        return out;
    }

    private static void verifyClassStructure(byte[] classBytes, String label) {
        try {
            ClassReader cr = new ClassReader(classBytes);
            ClassWriter cw = new ClassWriter(0);
            cr.accept(new CheckClassAdapter(cw, true), 0);
        } catch (RuntimeException ex) {
            throw new IllegalStateException("CheckClassAdapter failed for " + label + ": " + ex.getMessage(), ex);
        }
    }

    private static void writeEntry(ZipOutputStream zos, ZipEntry in, byte[] data, boolean stored) throws IOException {
        ZipEntry out = new ZipEntry(in.getName());
        if (in.getExtra() != null) {
            out.setExtra(in.getExtra());
        }
        if (in.getLastModifiedTime() != null) {
            out.setLastModifiedTime(in.getLastModifiedTime());
        } else if (in.getTime() != -1L) {
            out.setTime(in.getTime());
        }
        if (in.getComment() != null) {
            out.setComment(in.getComment());
        }
        if (stored) {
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

    private static boolean isSignatureEntry(String name) {
        if (!name.startsWith("META-INF/")) {
            return false;
        }
        String u = name.toUpperCase(Locale.ROOT);
        return u.endsWith(".SF") || u.endsWith(".RSA") || u.endsWith(".DSA") || u.endsWith(".EC");
    }

    private static byte[] stripManifestDigests(byte[] raw) {
        String text = new String(raw, StandardCharsets.UTF_8).replace("\r\n", "\n");
        String[] sections = text.split("\n\n", -1);
        List<String> kept = new ArrayList<>();
        for (int i = 0; i < sections.length; i++) {
            String sec = sections[i];
            if (i == 0) {
                kept.add(sec.replaceAll("^\n+|\n+$", ""));
                continue;
            }
            String[] lines = sec.split("\n", -1);
            List<String> filtered = new ArrayList<>();
            boolean hasName = false;
            for (String ln : lines) {
                if (ln.isEmpty() || DIGEST_LINE.matcher(ln).matches()) {
                    continue;
                }
                if (ln.startsWith("Name:")) {
                    hasName = true;
                }
                filtered.add(ln);
            }
            if (hasName && filtered.size() > 1) {
                kept.add(String.join("\r\n", filtered));
            }
        }
        return (String.join("\r\n\r\n", kept) + "\r\n").getBytes(StandardCharsets.UTF_8);
    }

    private static byte[] readEntry(ZipFile zf, ZipEntry ze) throws IOException {
        try (InputStream is = zf.getInputStream(ze);
             ByteArrayOutputStream baos = new ByteArrayOutputStream()) {
            byte[] buf = new byte[16384];
            int r;
            while ((r = is.read(buf)) != -1) {
                baos.write(buf, 0, r);
            }
            return baos.toByteArray();
        }
    }

    private static void moveReplace(Path src, Path dst) throws IOException {
        try {
            Files.move(src, dst, StandardCopyOption.REPLACE_EXISTING, StandardCopyOption.ATOMIC_MOVE);
        } catch (AtomicMoveNotSupportedException ex) {
            Files.move(src, dst, StandardCopyOption.REPLACE_EXISTING);
        }
    }
}
"""


def default_client_root() -> Path:
    local_app_data = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local"))
    return local_app_data / "OalgoCraft" / "_client"


def find_asm_jars(explicit_dir: str | None) -> list[str]:
    candidates: list[Path] = []
    if explicit_dir:
        candidates.append(Path(explicit_dir))
    repo_root = Path(__file__).resolve().parents[2]
    candidates.append(repo_root / "_client" / "libraries" / "org" / "ow2" / "asm")
    candidates.append(default_client_root() / "libraries" / "org" / "ow2" / "asm")
    for base in candidates:
        if base.is_dir():
            jars = sorted(str(p) for p in base.rglob("*.jar"))
            if jars:
                return jars
    return []


def find_jdk_executable(name: str, extra_fallbacks: list[Path]) -> str:
    found = shutil.which(name)
    if found:
        return found
    exe = f"{name}.exe" if os.name == "nt" else name
    java_home = os.environ.get("JAVA_HOME")
    if java_home:
        cand = Path(java_home) / "bin" / exe
        if cand.is_file():
            return str(cand)
    for cand in extra_fallbacks:
        if cand.is_file():
            return str(cand)
    if os.name == "nt":
        prog = Path(os.environ.get("ProgramFiles") or "C:/Program Files")
        for vendor in ("Eclipse Adoptium", "Java", "Microsoft", "Zulu"):
            vdir = prog / vendor
            if vdir.is_dir():
                for cand in sorted(vdir.glob(f"jdk-*/bin/{exe}"), reverse=True):
                    if cand.is_file():
                        return str(cand)
    return name


def run_asm_tool(mode: str, jars: list[Path], asm_dir: str | None) -> int:
    if not jars:
        return 0
    lib_jars = find_asm_jars(asm_dir)
    if not lib_jars:
        print("ERROR: OW2 ASM jars not found. Pass --asm-dir pointing to libraries/org/ow2/asm.", file=sys.stderr)
        return 2

    client_root = default_client_root()
    exe_suffix = ".exe" if os.name == "nt" else ""
    javac_bin = find_jdk_executable(
        "javac",
        [client_root / "runtime" / "java-25" / "bin" / f"javac{exe_suffix}"],
    )
    java_bin = find_jdk_executable(
        "java",
        [client_root / "runtime" / "java-25" / "bin" / f"java{exe_suffix}"],
    )

    cp = os.pathsep.join(lib_jars)
    with tempfile.TemporaryDirectory(prefix="swarm_run13_iv_") as tmp:
        src = Path(tmp) / "SwarmRun13IvPatcher.java"
        src.write_text(JAVA_PATCHER_SOURCE, encoding="utf-8", newline="\n")
        res = subprocess.run([javac_bin, "-cp", cp, str(src)], capture_output=True, text=True)
        if res.returncode != 0:
            if res.stdout:
                print(res.stdout, file=sys.stderr)
            if res.stderr:
                print(res.stderr, file=sys.stderr)
            return res.returncode
        run_cp = cp + os.pathsep + tmp
        cmd = [java_bin, "-cp", run_cp, "SwarmRun13IvPatcher", mode] + [str(j) for j in jars]
        return subprocess.run(cmd).returncode


def check_archives(jars: list[Path]) -> int:
    issues = 0
    for jp in jars:
        fname = jp.name
        with zipfile.ZipFile(jp, "r") as zf:
            bad = zf.testzip()
            if bad is not None:
                print(f"CORRUPT_ZIP_ENTRY: {fname} :: {bad}", file=sys.stderr)
                issues += 1
                continue
            for info in zf.infolist():
                if is_signature_entry(info.filename):
                    print(f"SIGNATURE_PRESENT: {fname} :: {info.filename}", file=sys.stderr)
                    issues += 1
                if info.filename.endswith(".jar") and info.compress_type != zipfile.ZIP_STORED:
                    print(f"NESTED_JAR_NOT_STORED: {fname} :: {info.filename}", file=sys.stderr)
                    issues += 1
    return issues


def collect_target_jars(paths: list[str]) -> list[Path]:
    jars: list[Path] = []
    seen: set[Path] = set()
    for raw in paths:
        p = Path(raw)
        if p.is_dir():
            for name in TARGET_JARS:
                cand = p / name
                if cand.is_file():
                    res = cand.resolve()
                    if res not in seen:
                        seen.add(res)
                        jars.append(cand)
        elif p.is_file() and p.suffix.lower() == ".jar" and p.name in TARGET_SET:
            res = p.resolve()
            if res not in seen:
                seen.add(res)
                jars.append(p)
    return jars


def main() -> int:
    parser = argparse.ArgumentParser(description="Swarm Run 13 (MC 26.4) Immersive Vehicles N26 patcher.")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--apply", nargs="+", metavar="PATH", help="Target jar(s) or mods/ directory to patch in place.")
    group.add_argument("--check", nargs="+", metavar="PATH", help="Verify target jar(s) or mods/ directory.")
    parser.add_argument("--asm-dir", help="Directory containing OW2 ASM 9.x jars.")
    args = parser.parse_args()

    jars = collect_target_jars(args.apply if args.apply else args.check)
    if not jars:
        print("No target .jar files found.", file=sys.stderr)
        return 1

    if args.apply:
        rc = run_asm_tool("apply", jars, args.asm_dir)
        if rc != 0:
            return rc
        print(f"Run 13 IV --apply completed on {len(jars)} jar(s).")
        return 0

    rc_asm = run_asm_tool("check", jars, args.asm_dir)
    rc_zip = check_archives(jars)
    problems = (1 if rc_asm != 0 else 0) + rc_zip
    print(f"Checked {len(jars)} target jar(s): {problems} problem(s).")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
