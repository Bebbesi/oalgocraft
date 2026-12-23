#!/usr/bin/env python3
"""
v22 P0 tooltip NPE fix for Malum-Suite-26.4.jar:
`NullPointerException: Cannot invoke "HolderLookup$Provider.holderOrThrow(ResourceKey)"
 because the return value of "Item$TooltipContext.registries()" is null`
at `CurioProspectorBelt.addExtraTooltipLines(CurioProspectorBelt.java:31)`.

Root cause:
  When JEI / Creative search trees / `Item.TooltipContext.EMPTY` build item tooltips
  without a live level/registry lookup, `Item.TooltipContext.registries()` returns
  `null`. `CurioProspectorBelt.addExtraTooltipLines` dereferences `context.registries()`
  unconditionally to look up `Enchantments.FORTUNE`.

Fix (idempotent, deterministic, JAR-wide scan + patch):
  1. Adds `private static Component oalgo$safeGetFortuneName(Item$TooltipContext)`:
     - Returns `null` if `context == null` or `context.registries() == null`.
     - Wraps `Enchantment.getFullname(registries.holderOrThrow(Enchantments.FORTUNE), 3)`
       in `try/catch (IllegalStateException)` returning `null` if the enchantment
       registry entry is unavailable.
  2. Rewrites `CurioProspectorBelt.addExtraTooltipLines(Consumer, Item$TooltipContext)`:
     - Calls `oalgo$safeGetFortuneName(context)`.
     - Emits the `"enchanted_explosions"` tooltip line only when `fortune != null`,
       while always emitting the `"ore_prospecting"` tooltip line cleanly.
  3. Verifies JAR-wide that 0 unguarded `Item$TooltipContext.registries()` call sites
     remain anywhere in `Malum-Suite-26.4.jar`.

All transforms use `ClassReader.accept(cn, 0)` + `ClassWriter.COMPUTE_MAXS` + explicit
`FrameNode`s only (`BasicVerifier`-checked before writing).
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

TARGET_JAR = "Malum-Suite-26.4.jar"

DEFAULT_ASM_DIRS = [
    os.path.join(os.environ.get("LOCALAPPDATA", ""), "OalgoCraft", "_client", "libraries", "org", "ow2", "asm"),
    os.path.join(os.path.expanduser("~"), ".gradle", "caches", "modules-2", "files-2.1", "org.ow2.asm"),
]

JAVA_SRC = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;

public class PatchMalumTooltipRegistries {
    static final String BELT_ENTRY =
            "com/sammy/malum/common/item/curiosities/curios/sets/prospector/CurioProspectorBelt.class";
    static final String BELT_OWNER =
            "com/sammy/malum/common/item/curiosities/curios/sets/prospector/CurioProspectorBelt";

    static final String TOOLTIP_CTX = "net/minecraft/world/item/Item$TooltipContext";
    static final String TOOLTIP_CTX_DESC = "L" + TOOLTIP_CTX + ";";
    static final String HOLDER_PROVIDER = "net/minecraft/core/HolderLookup$Provider";
    static final String HOLDER_PROVIDER_DESC = "L" + HOLDER_PROVIDER + ";";
    static final String COMPONENT = "net/minecraft/network/chat/Component";
    static final String COMPONENT_DESC = "L" + COMPONENT + ";";
    static final String MUTABLE_COMPONENT = "net/minecraft/network/chat/MutableComponent";
    static final String MUTABLE_COMPONENT_DESC = "L" + MUTABLE_COMPONENT + ";";
    static final String CONSUMER = "java/util/function/Consumer";
    static final String CONSUMER_DESC = "L" + CONSUMER + ";";
    static final String ENCHANTMENTS = "net/minecraft/world/item/enchantment/Enchantments";
    static final String ENCHANTMENT = "net/minecraft/world/item/enchantment/Enchantment";
    static final String RESOURCE_KEY_DESC = "Lnet/minecraft/resources/ResourceKey;";
    static final String HOLDER_DESC = "Lnet/minecraft/core/Holder;";
    static final String CHAT_FORMATTING = "net/minecraft/ChatFormatting";
    static final String CHAT_FORMATTING_DESC = "L" + CHAT_FORMATTING + ";";
    static final String COMPONENT_HELPER = "com/sammy/malum/core/helpers/ComponentHelper";
    static final String ISE = "java/lang/IllegalStateException";

    static final String TARGET_METHOD_NAME = "addExtraTooltipLines";
    static final String TARGET_METHOD_DESC = "(" + CONSUMER_DESC + TOOLTIP_CTX_DESC + ")V";
    static final String HELPER_NAME = "oalgo$safeGetFortuneName";
    static final String HELPER_DESC = "(" + TOOLTIP_CTX_DESC + ")" + COMPONENT_DESC;

    static boolean isSigEntry(String name) {
        if (!name.startsWith("META-INF/")) return false;
        String up = name.toUpperCase(Locale.ROOT);
        return up.endsWith(".SF") || up.endsWith(".RSA") || up.endsWith(".DSA") || up.endsWith(".EC");
    }

    static byte[] readAll(InputStream is) throws IOException {
        ByteArrayOutputStream bos = new ByteArrayOutputStream();
        byte[] buf = new byte[16384];
        int n;
        while ((n = is.read(buf)) >= 0) bos.write(buf, 0, n);
        return bos.toByteArray();
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (m.name.equals(name) && m.desc.equals(desc)) return m;
        }
        return null;
    }

    static boolean isRegistriesCall(AbstractInsnNode n) {
        if (n.getType() != AbstractInsnNode.METHOD_INSN) return false;
        MethodInsnNode mi = (MethodInsnNode) n;
        return mi.owner.equals(TOOLTIP_CTX)
                && mi.name.equals("registries")
                && mi.desc.equals("()" + HOLDER_PROVIDER_DESC);
    }

    static boolean callsHelper(MethodNode m) {
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getType() == AbstractInsnNode.METHOD_INSN) {
                MethodInsnNode mi = (MethodInsnNode) n;
                if (mi.owner.equals(BELT_OWNER) && mi.name.equals(HELPER_NAME) && mi.desc.equals(HELPER_DESC)) {
                    return true;
                }
            }
        }
        return false;
    }

    static boolean hasRawRegistriesCall(MethodNode m) {
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (isRegistriesCall(n)) return true;
        }
        return false;
    }

    static boolean checkBeltClass(ClassNode cn) {
        MethodNode helper = findMethod(cn, HELPER_NAME, HELPER_DESC);
        MethodNode target = findMethod(cn, TARGET_METHOD_NAME, TARGET_METHOD_DESC);
        if (helper == null || target == null) return false;
        return callsHelper(target) && !hasRawRegistriesCall(target) && hasRawRegistriesCall(helper);
    }

    static MethodNode buildHelperMethod() {
        MethodNode m = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                HELPER_NAME,
                HELPER_DESC,
                null,
                null);

        LabelNode lRetNull = new LabelNode();
        LabelNode lTryStart = new LabelNode();
        LabelNode lTryEnd = new LabelNode();
        LabelNode lCatch = new LabelNode();

        m.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, ISE));

        InsnList ins = m.instructions;
        // if (context == null) return null;
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new JumpInsnNode(Opcodes.IFNULL, lRetNull));

        // HolderLookup.Provider registries = context.registries();
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new MethodInsnNode(
                Opcodes.INVOKEINTERFACE,
                TOOLTIP_CTX,
                "registries",
                "()" + HOLDER_PROVIDER_DESC,
                true));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 1));

        // if (registries == null) return null;
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new JumpInsnNode(Opcodes.IFNULL, lRetNull));

        // try { return Enchantment.getFullname(registries.holderOrThrow(Enchantments.FORTUNE), 3); }
        ins.add(lTryStart);
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new FieldInsnNode(Opcodes.GETSTATIC, ENCHANTMENTS, "FORTUNE", RESOURCE_KEY_DESC));
        ins.add(new MethodInsnNode(
                Opcodes.INVOKEINTERFACE,
                HOLDER_PROVIDER,
                "holderOrThrow",
                "(" + RESOURCE_KEY_DESC + ")" + HOLDER_DESC,
                true));
        ins.add(new InsnNode(Opcodes.ICONST_3));
        ins.add(new MethodInsnNode(
                Opcodes.INVOKESTATIC,
                ENCHANTMENT,
                "getFullname",
                "(" + HOLDER_DESC + "I)" + COMPONENT_DESC,
                false));
        ins.add(lTryEnd);
        ins.add(new InsnNode(Opcodes.ARETURN));

        // catch (IllegalStateException e) { return null; }
        ins.add(lCatch);
        ins.add(new FrameNode(
                Opcodes.F_FULL,
                2,
                new Object[] { TOOLTIP_CTX, HOLDER_PROVIDER },
                1,
                new Object[] { ISE }));
        ins.add(new InsnNode(Opcodes.POP));
        ins.add(new InsnNode(Opcodes.ACONST_NULL));
        ins.add(new InsnNode(Opcodes.ARETURN));

        // lRetNull: return null;
        ins.add(lRetNull);
        ins.add(new FrameNode(
                Opcodes.F_FULL,
                1,
                new Object[] { TOOLTIP_CTX },
                0,
                new Object[0]));
        ins.add(new InsnNode(Opcodes.ACONST_NULL));
        ins.add(new InsnNode(Opcodes.ARETURN));

        return m;
    }

    static void patchBeltClass(ClassNode cn) {
        MethodNode target = findMethod(cn, TARGET_METHOD_NAME, TARGET_METHOD_DESC);
        if (target == null) {
            throw new IllegalStateException("Missing " + TARGET_METHOD_NAME + TARGET_METHOD_DESC);
        }
        if (findMethod(cn, HELPER_NAME, HELPER_DESC) == null) {
            cn.methods.add(buildHelperMethod());
        }

        // Rebuild addExtraTooltipLines with explicit StackMapTable frame and null-safe fortune lookup.
        target.instructions.clear();
        target.tryCatchBlocks.clear();
        if (target.localVariables != null) target.localVariables.clear();

        LabelNode lAfterFortune = new LabelNode();
        InsnList ins = target.instructions;

        // Component fortune = oalgo$safeGetFortuneName(context);
        ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, BELT_OWNER, HELPER_NAME, HELPER_DESC, false));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 3));

        // if (fortune != null) { consumer.accept(ComponentHelper.positiveCurioEffect("enchanted_explosions", fortune.copy().withStyle(ChatFormatting.BLUE))); }
        ins.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ins.add(new JumpInsnNode(Opcodes.IFNULL, lAfterFortune));

        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new LdcInsnNode("enchanted_explosions"));
        ins.add(new InsnNode(Opcodes.ICONST_1));
        ins.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Object"));
        ins.add(new InsnNode(Opcodes.DUP));
        ins.add(new InsnNode(Opcodes.ICONST_0));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, COMPONENT, "copy", "()" + MUTABLE_COMPONENT_DESC, true));
        ins.add(new FieldInsnNode(Opcodes.GETSTATIC, CHAT_FORMATTING, "BLUE", CHAT_FORMATTING_DESC));
        ins.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL,
                MUTABLE_COMPONENT,
                "withStyle",
                "(" + CHAT_FORMATTING_DESC + ")" + MUTABLE_COMPONENT_DESC,
                false));
        ins.add(new InsnNode(Opcodes.AASTORE));
        ins.add(new MethodInsnNode(
                Opcodes.INVOKESTATIC,
                COMPONENT_HELPER,
                "positiveCurioEffect",
                "(Ljava/lang/String;[Ljava/lang/Object;)" + COMPONENT_DESC,
                false));
        ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, CONSUMER, "accept", "(Ljava/lang/Object;)V", true));

        // lAfterFortune: consumer.accept(ComponentHelper.positiveCurioEffect("ore_prospecting"));
        ins.add(lAfterFortune);
        ins.add(new FrameNode(
                Opcodes.F_FULL,
                4,
                new Object[] { BELT_OWNER, CONSUMER, TOOLTIP_CTX, COMPONENT },
                0,
                new Object[0]));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new LdcInsnNode("ore_prospecting"));
        ins.add(new InsnNode(Opcodes.ICONST_0));
        ins.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Object"));
        ins.add(new MethodInsnNode(
                Opcodes.INVOKESTATIC,
                COMPONENT_HELPER,
                "positiveCurioEffect",
                "(Ljava/lang/String;[Ljava/lang/Object;)" + COMPONENT_DESC,
                false));
        ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, CONSUMER, "accept", "(Ljava/lang/Object;)V", true));
        ins.add(new InsnNode(Opcodes.RETURN));
    }

    static byte[] emitAndVerify(ClassNode cn) throws Exception {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();

        ClassNode verifyNode = new ClassNode();
        new ClassReader(out).accept(verifyNode, 0);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode m : verifyNode.methods) {
            if (m.instructions.size() > 0) {
                analyzer.analyze(verifyNode.name, m);
            }
        }
        return out;
    }

    static List<String> findUnguardedRegistriesCalls(ZipFile zf, byte[] beltOverride) throws IOException {
        List<String> unguarded = new ArrayList<>();
        Enumeration<? extends ZipEntry> en = zf.entries();
        while (en.hasMoreElements()) {
            ZipEntry ze = en.nextElement();
            String name = ze.getName();
            if (!name.endsWith(".class")) continue;
            byte[] bytes;
            if (beltOverride != null && name.equals(BELT_ENTRY)) {
                bytes = beltOverride;
            } else {
                try (InputStream is = zf.getInputStream(ze)) {
                    bytes = readAll(is);
                }
            }
            ClassNode cn = new ClassNode();
            new ClassReader(bytes).accept(cn, ClassReader.SKIP_DEBUG);
            for (MethodNode m : cn.methods) {
                if (cn.name.equals(BELT_OWNER) && m.name.equals(HELPER_NAME) && m.desc.equals(HELPER_DESC)) {
                    continue;
                }
                if (hasRawRegistriesCall(m)) {
                    unguarded.add(cn.name + "." + m.name + m.desc);
                }
            }
        }
        return unguarded;
    }

    public static void main(String[] args) throws Exception {
        if (args.length != 2) {
            System.err.println("Usage: PatchMalumTooltipRegistries <check|apply> <jar>");
            System.exit(2);
        }
        boolean checkOnly = "check".equals(args[0]);
        if (!checkOnly && !"apply".equals(args[0])) {
            System.err.println("Unknown mode: " + args[0]);
            System.exit(2);
        }
        Path jarPath = Paths.get(args[1]);
        if (!Files.isRegularFile(jarPath)) {
            System.err.println("ERROR: jar not found: " + jarPath);
            System.exit(2);
        }

        byte[] beltBytes;
        List<String> unguardedBefore;
        try (ZipFile zf = new ZipFile(jarPath.toFile())) {
            ZipEntry ze = zf.getEntry(BELT_ENTRY);
            if (ze == null) {
                System.err.println("ERROR: missing " + BELT_ENTRY + " in " + jarPath);
                System.exit(2);
            }
            try (InputStream is = zf.getInputStream(ze)) {
                beltBytes = readAll(is);
            }
            unguardedBefore = findUnguardedRegistriesCalls(zf, null);
        }

        ClassNode beltNode = new ClassNode();
        new ClassReader(beltBytes).accept(beltNode, 0);
        boolean beltDone = checkBeltClass(beltNode);
        boolean allClean = beltDone && unguardedBefore.isEmpty();

        if (checkOnly) {
            if (allClean) {
                System.out.println("CHECK OK: " + jarPath.getFileName()
                        + " (CurioProspectorBelt=ok, unguarded_registries_calls=0).");
                System.exit(0);
            } else {
                System.out.println("CHECK FAILED: " + jarPath.getFileName()
                        + " (CurioProspectorBelt=" + beltDone
                        + ", unguarded_registries_calls=" + unguardedBefore + ").");
                System.exit(1);
            }
        }

        if (allClean) {
            System.out.println("ALREADY_PATCHED: " + jarPath.getFileName() + " (0 changes).");
            System.exit(0);
        }

        patchBeltClass(beltNode);
        byte[] patchedBelt = emitAndVerify(beltNode);

        // Ensure no other unguarded registries() calls exist in the JAR
        try (ZipFile zf = new ZipFile(jarPath.toFile())) {
            List<String> remaining = findUnguardedRegistriesCalls(zf, patchedBelt);
            if (!remaining.isEmpty()) {
                System.err.println("ERROR: unguarded TooltipContext.registries() calls remain: " + remaining);
                System.exit(2);
            }
        }

        Path tmp = jarPath.resolveSibling(jarPath.getFileName().toString() + ".tmp");
        try {
            try (ZipFile zin = new ZipFile(jarPath.toFile());
                 ZipOutputStream zout = new ZipOutputStream(Files.newOutputStream(tmp))) {
                Set<String> seen = new HashSet<>();
                Enumeration<? extends ZipEntry> en = zin.entries();
                while (en.hasMoreElements()) {
                    ZipEntry ze = en.nextElement();
                    String name = ze.getName();
                    if (isSigEntry(name) || !seen.add(name)) continue;
                    byte[] payload;
                    if (name.equals(BELT_ENTRY)) {
                        payload = patchedBelt;
                    } else {
                        try (InputStream is = zin.getInputStream(ze)) {
                            payload = readAll(is);
                        }
                    }
                    ZipEntry outE = new ZipEntry(name);
                    outE.setTime(ze.getTime());
                    if (ze.isDirectory() || name.toLowerCase(Locale.ROOT).endsWith(".jar")
                            || ze.getMethod() == ZipEntry.STORED) {
                        outE.setMethod(ZipEntry.STORED);
                        outE.setSize(payload.length);
                        outE.setCompressedSize(payload.length);
                        CRC32 crc = new CRC32();
                        crc.update(payload);
                        outE.setCrc(crc.getValue());
                    } else {
                        outE.setMethod(ZipEntry.DEFLATED);
                    }
                    zout.putNextEntry(outE);
                    if (payload.length > 0) zout.write(payload);
                    zout.closeEntry();
                }
            }
            Files.move(tmp, jarPath, StandardCopyOption.REPLACE_EXISTING, StandardCopyOption.ATOMIC_MOVE);
        } finally {
            Files.deleteIfExists(tmp);
        }
        System.out.println("PATCHED: " + jarPath.getFileName() + " (1 class updated, 0 unguarded calls remaining).");
    }
}
"""


def find_asm_jars(asm_dir: str | None) -> list[Path]:
    cands = [Path(asm_dir)] if asm_dir else [Path(d) for d in DEFAULT_ASM_DIRS]
    prefixes = ("asm-9.", "asm-tree-9.", "asm-commons-9.", "asm-util-9.", "asm-analysis-9.")
    for d in cands:
        if d.is_dir():
            jars = sorted(d.rglob("*.jar"))
            by_prefix: dict[str, Path] = {}
            for j in jars:
                if "-sources" in j.name or "-javadoc" in j.name:
                    continue
                for pfx in prefixes:
                    if j.name.startswith(pfx):
                        by_prefix[pfx] = j
            if all(pfx in by_prefix for pfx in ("asm-9.", "asm-tree-9.", "asm-util-9.", "asm-analysis-9.")):
                return list(by_prefix.values())
    raise FileNotFoundError("OW2 ASM 9.x jars not found; pass --asm-dir")


def find_java_tools() -> tuple[str, str]:
    javac = shutil.which("javac")
    java = shutil.which("java")
    if javac and java:
        return javac, java
    for base in (
        Path(r"C:\oalgocraft\_build\jdk25\bin"),
        Path(r"C:\Program Files\Eclipse Adoptium\jdk-25.0.5.10002-hotspot\bin"),
        Path(r"C:\Program Files\Eclipse Adoptium\jdk-21.0.12.8-hotspot\bin"),
    ):
        if (base / "javac.exe").is_file() and (base / "java.exe").is_file():
            return str(base / "javac.exe"), str(base / "java.exe")
    raise FileNotFoundError("JDK javac/java not found")


def resolve_jar(path_arg: str) -> Path:
    p = Path(path_arg)
    if p.is_file():
        return p
    cand = p / TARGET_JAR
    if cand.is_file():
        return cand
    raise FileNotFoundError(f"Could not find {TARGET_JAR} in {p}")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="Guard Malum TooltipContext.registries() calls against null registries."
    )
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--apply", metavar="PATH", help="Mods directory or Malum-Suite jar to patch.")
    g.add_argument("--check", metavar="PATH", help="Mods directory or Malum-Suite jar to verify.")
    ap.add_argument("--asm-dir", help="Directory containing OW2 ASM 9.x jars.")
    args = ap.parse_args(argv)

    try:
        jar_path = resolve_jar(args.apply or args.check)
    except FileNotFoundError as exc:
        sys.stderr.write(f"ERROR: {exc}\n")
        return 2
    mode = "check" if args.check else "apply"
    asm_jars = find_asm_jars(args.asm_dir)
    cp = os.pathsep.join(str(j) for j in asm_jars)
    javac, java = find_java_tools()

    with tempfile.TemporaryDirectory(prefix="v22_malum_tooltip_") as td:
        src = Path(td) / "PatchMalumTooltipRegistries.java"
        src.write_text(JAVA_SRC, encoding="utf-8")
        c = subprocess.run([javac, "-cp", cp, "-d", td, str(src)], capture_output=True)
        if c.returncode != 0:
            sys.stderr.write(c.stderr.decode("utf-8", "replace"))
            return 2
        r = subprocess.run(
            [java, "-cp", td + os.pathsep + cp, "PatchMalumTooltipRegistries", mode, str(jar_path)],
            capture_output=True,
        )
        if r.stdout:
            sys.stdout.write(r.stdout.decode("utf-8", "replace"))
        if r.stderr:
            sys.stderr.write(r.stderr.decode("utf-8", "replace"))
        return r.returncode


if __name__ == "__main__":
    sys.exit(main())
