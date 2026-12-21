r"""Swarm Phase 3r PointBlank 26.4 GeckoLib RenderUtil.transformToBone conflict fix (MC 26.4).

Deterministic, idempotent --apply / --check OW2 ASM 9.x patcher resolving a pack-wide
GeckoLib 5.6 bone-attachment regression caused by `pointblank-neoforge-26.4-2.2.0.jar`:

- **Root cause:** `com.vicmatskiv.pointblank.mixin.RenderUtilMixin` applied a global
  `@Overwrite` to `com.geckolib.util.RenderUtil.transformToBone(PoseStack, GeoBone)` that
  omitted the trailing `bone.translateToPivotPoint(poseStack)` call present in GeckoLib 5.6.
  Because `RenderUtil.prepMatrixForBone` ends with `bone.translateAwayFromPivotPoint(poseStack)`,
  stripping `translateToPivotPoint` shifted every GeckoLib `ItemArmorGeoLayer`,
  `BlockAndItemGeoLayer`, and `PerBoneRender` attachment across the entire modpack by
  `-bone.pivot / 16` (e.g. dropping Mowzie's Mobs Umvuthana masks ~1.74 blocks onto the floor,
  hiding Umvuthi's 3D sun inside its tail, and offsetting Iron's Spellbooks / Ars Nouveau /
  Occultism / Oritech / JEGN / NTGL / HAPI bone attachments).
- **Fix (100% preserving PointBlank gun/attachment/hand/muzzle/shell/projectile math):**
  1. Remove `"RenderUtilMixin"` from `pointblank.mixins.json`, restoring official GeckoLib 5.6
     `RenderUtil.transformToBone(PoseStack, GeoBone)` for all GeckoLib mods.
  2. Wrap all 9 PointBlank `PerBoneRender` lambda callbacks across its 6 `addPerBoneRender`
     layers (`AttachmentLayer`, `GunHandsItemLayer`, `MuzzleFlashItemLayer`,
     `MuzzlePoseCaptureLayer`, `ShellEjectionPoseCaptureLayer`,
     `ProjectileItemRenderer$EffectsLayer`) with:
     ```java
     PoseStack ps = renderPassInfo.poseStack();
     ps.pushPose();
     bone.translateAwayFromPivotPoint(ps);
     try {
         // original callback body
     } finally {
         ps.popPose();
     }
     ```
     This cancels the restored trailing `bone.translateToPivotPoint(ps)` to exact matrix
     identity inside PointBlank's own callbacks while leaving every other GeckoLib mod
     completely untouched.

Preserves `ZIP_STORED` on all nested `.jar` archives and directories and strips JAR signatures.

Usage:
    python port/tools/patch_swarm_p3r_pointblank_renderutil_26_4.py --apply <mods_dir> [--asm-dir <path>]
    python port/tools/patch_swarm_p3r_pointblank_renderutil_26_4.py --check <mods_dir> [--asm-dir <path>]
Exit codes: 0 ok / patched, 1 pending (--check) or failure, 2 usage / tooling error.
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

POINTBLANK_JAR = "pointblank-neoforge-26.4-2.2.0.jar"
MARKER_ENTRY = "META-INF/oalgo-p3r-pointblank-renderutil-26.4.marker"


def _default_java_candidates(tool: str) -> tuple[str, ...]:
    ext = ".exe" if os.name == "nt" else ""
    java_home = os.environ.get("JAVA_HOME")
    cands: list[str] = []
    if java_home:
        cands.append(str(Path(java_home) / "bin" / f"{tool}{ext}"))
    local_app = os.environ.get("LOCALAPPDATA")
    if local_app:
        cands.append(str(Path(local_app) / "OalgoCraft" / "_client" / "runtime" / "java-25" / "bin" / f"{tool}{ext}"))
    return tuple(cands)


def _default_asm_roots() -> tuple[Path, ...]:
    roots: list[Path] = []
    for env_key in ("OALGO_ASM_DIR", "ASM_DIR"):
        val = os.environ.get(env_key)
        if val:
            roots.append(Path(val))
    roots.append(Path.home() / ".gradle" / "caches" / "modules-2" / "files-2.1" / "org.ow2.asm")
    roots.append(Path.home() / ".m2" / "repository" / "org" / "ow2" / "asm")
    local_app = os.environ.get("LOCALAPPDATA")
    if local_app:
        roots.append(Path(local_app) / "OalgoCraft" / "_client" / "libraries" / "org" / "ow2" / "asm")
    return tuple(roots)


JAVA_PATCHER_SOURCE = r"""
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.time.LocalDateTime;
import java.util.*;
import java.util.regex.*;
import java.util.zip.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

public final class SwarmP3rPointBlankRenderUtilPatcher {
    private static final String POINTBLANK_JAR = "pointblank-neoforge-26.4-2.2.0.jar";
    private static final String MIXINS_JSON = "pointblank.mixins.json";
    private static final String MARKER_ENTRY = "META-INF/oalgo-p3r-pointblank-renderutil-26.4.marker";
    private static final byte[] MARKER_BYTES = "p3r-pointblank-renderutil-26.4\n".getBytes(StandardCharsets.UTF_8);
    private static final LocalDateTime FIXED_TIME = LocalDateTime.of(2026, 1, 1, 0, 0, 0);
    private static final int IO_BUF = 65536;

    private static final String RENDER_PASS_INFO = "com/geckolib/renderer/base/RenderPassInfo";
    private static final String GEO_BONE = "com/geckolib/cache/model/GeoBone";
    private static final String SUBMIT_COLLECTOR = "net/minecraft/client/renderer/SubmitNodeCollector";
    private static final String POSE_STACK = "com/mojang/blaze3d/vertex/PoseStack";
    private static final String PER_BONE_TAIL =
            "L" + RENDER_PASS_INFO + ";L" + GEO_BONE + ";L" + SUBMIT_COLLECTOR + ";)V";

    private static final Map<String, List<String>> TARGET_LAMBDAS = createTargets();

    private static Map<String, List<String>> createTargets() {
        Map<String, List<String>> m = new LinkedHashMap<>();
        m.put("com/vicmatskiv/pointblank/client/render/layer/AttachmentLayer.class",
                List.of("lambda$addPerBoneRender$2"));
        m.put("com/vicmatskiv/pointblank/client/render/layer/GunHandsItemLayer.class",
                List.of("lambda$addPerBoneRender$1", "lambda$addPerBoneRender$3"));
        m.put("com/vicmatskiv/pointblank/client/render/layer/MuzzleFlashItemLayer.class",
                List.of("lambda$registerMainModelFlashRenders$1"));
        m.put("com/vicmatskiv/pointblank/client/render/layer/MuzzlePoseCaptureLayer.class",
                List.of("lambda$registerAttachmentMuzzleCaptures$2", "lambda$registerMainModelMuzzleCaptures$1"));
        m.put("com/vicmatskiv/pointblank/client/render/layer/ShellEjectionPoseCaptureLayer.class",
                List.of("lambda$registerAttachmentCapture$2", "lambda$registerMainModelCapture$1"));
        m.put("com/vicmatskiv/pointblank/client/render/ProjectileItemRenderer$EffectsLayer.class",
                List.of("lambda$addPerBoneRender$1"));
        return Collections.unmodifiableMap(m);
    }

    public static void main(String[] args) throws Exception {
        if (args.length != 2 || !(args[0].equals("apply") || args[0].equals("check"))) {
            System.err.println("Usage: SwarmP3rPointBlankRenderUtilPatcher <apply|check> <mods_dir>");
            System.exit(2);
        }
        boolean checkOnly = args[0].equals("check");
        Path modsDir = Paths.get(args[1]);
        Path jarPath = modsDir.resolve(POINTBLANK_JAR);
        if (!Files.isRegularFile(jarPath)) {
            System.err.println("ERROR: missing " + jarPath);
            System.exit(1);
        }
        boolean ok = processPointBlank(jarPath, checkOnly);
        if (checkOnly) {
            System.out.println("CHECK_RESULT=" + (ok ? "PATCHED" : "PENDING"));
            System.exit(ok ? 0 : 1);
        }
        System.out.println("APPLY_RESULT=OK");
    }

    private static boolean processPointBlank(Path jarPath, boolean checkOnly) throws Exception {
        byte[] mixinsRaw;
        Map<String, byte[]> classRaws = new LinkedHashMap<>();
        boolean hasMarker;
        boolean hasSignatures = false;

        try (ZipFile zf = new ZipFile(jarPath.toFile())) {
            mixinsRaw = readEntry(zf, MIXINS_JSON);
            if (mixinsRaw == null) {
                throw new IllegalStateException("Missing " + MIXINS_JSON + " in " + jarPath);
            }
            for (String clsEntry : TARGET_LAMBDAS.keySet()) {
                byte[] raw = readEntry(zf, clsEntry);
                if (raw == null) {
                    throw new IllegalStateException("Missing target class " + clsEntry + " in " + jarPath);
                }
                classRaws.put(clsEntry, raw);
            }
            byte[] markerBytes = readEntry(zf, MARKER_ENTRY);
            hasMarker = markerBytes != null && Arrays.equals(markerBytes, MARKER_BYTES);
            Enumeration<? extends ZipEntry> en = zf.entries();
            while (en.hasMoreElements()) {
                if (isSignatureFile(en.nextElement().getName())) {
                    hasSignatures = true;
                    break;
                }
            }
        }

        String mixinsText = new String(mixinsRaw, StandardCharsets.UTF_8);
        boolean mixinsPatched = !hasRenderUtilMixin(mixinsText);

        Map<String, ClassNode> nodes = new LinkedHashMap<>();
        int patchedClasses = 0;
        for (Map.Entry<String, byte[]> e : classRaws.entrySet()) {
            ClassNode cn = readClass(e.getValue());
            nodes.put(e.getKey(), cn);
            if (isClassPatched(cn, TARGET_LAMBDAS.get(e.getKey()))) {
                patchedClasses++;
            }
        }
        boolean allClassesPatched = patchedClasses == TARGET_LAMBDAS.size();

        if (checkOnly) {
            System.out.println(
                    "POINTBLANK: mixinsJson=" + (mixinsPatched ? "PATCHED" : "PENDING")
                    + " perBoneLayers=" + patchedClasses + "/" + TARGET_LAMBDAS.size()
                    + " marker=" + (hasMarker ? "OK" : "PENDING")
                    + " sigs=" + (hasSignatures ? "PRESENT" : "NONE"));
            return mixinsPatched && allClassesPatched && hasMarker && !hasSignatures;
        }

        if (mixinsPatched && allClassesPatched && hasMarker && !hasSignatures) {
            System.out.println("POINTBLANK: already patched (no-op)");
            return true;
        }

        Map<String, byte[]> replacements = new LinkedHashMap<>();
        if (!mixinsPatched) {
            String updatedJson = removeRenderUtilMixin(mixinsText);
            if (hasRenderUtilMixin(updatedJson)) {
                throw new IllegalStateException("Failed to remove RenderUtilMixin from " + MIXINS_JSON);
            }
            replacements.put(MIXINS_JSON, updatedJson.getBytes(StandardCharsets.UTF_8));
        }

        for (Map.Entry<String, List<String>> e : TARGET_LAMBDAS.entrySet()) {
            String clsEntry = e.getKey();
            ClassNode cn = nodes.get(clsEntry);
            if (!isClassPatched(cn, e.getValue())) {
                patchLayerClass(cn, e.getValue());
                replacements.put(clsEntry, writeAndVerify(cn));
            }
        }

        if (!hasMarker) {
            replacements.put(MARKER_ENTRY, MARKER_BYTES);
        }

        rewriteJar(jarPath, replacements);
        System.out.println("POINTBLANK: patched successfully (" + replacements.size() + " updated entries)");
        return true;
    }

    private static boolean hasRenderUtilMixin(String json) {
        return json.contains("\"RenderUtilMixin\"");
    }

    private static String removeRenderUtilMixin(String json) {
        // Remove standalone line `"RenderUtilMixin",` (or trailing `"RenderUtilMixin"` with preceding comma)
        Pattern pLineWithComma = Pattern.compile("(?m)^[ \\t]*\"RenderUtilMixin\"[ \\t]*,[ \\t]*\\r?\\n");
        Matcher m1 = pLineWithComma.matcher(json);
        if (m1.find()) {
            return m1.replaceFirst("");
        }
        Pattern pLastEntry = Pattern.compile(",[ \\t]*\\r?\\n[ \\t]*\"RenderUtilMixin\"[ \\t]*(?=\\r?\\n)");
        Matcher m2 = pLastEntry.matcher(json);
        if (m2.find()) {
            return m2.replaceFirst("");
        }
        throw new IllegalStateException("Could not match RenderUtilMixin line in pointblank.mixins.json");
    }

    private static boolean isClassPatched(ClassNode cn, List<String> lambdaNames) {
        for (String name : lambdaNames) {
            MethodNode mn = findPerBoneLambda(cn, name);
            if (mn == null || !isLambdaPatched(mn)) {
                return false;
            }
        }
        return true;
    }

    private static boolean isLambdaPatched(MethodNode mn) {
        return hasMethodCall(
                mn, Opcodes.INVOKEVIRTUAL, GEO_BONE,
                "translateAwayFromPivotPoint", "(L" + POSE_STACK + ";)V");
    }

    private static MethodNode findPerBoneLambda(ClassNode cn, String name) {
        MethodNode found = null;
        for (MethodNode m : cn.methods) {
            if (m.name.equals(name) && m.desc.endsWith(PER_BONE_TAIL)) {
                if (found != null) {
                    throw new IllegalStateException("Ambiguous lambda " + name + " in " + cn.name);
                }
                found = m;
            }
        }
        return found;
    }

    private static void patchLayerClass(ClassNode cn, List<String> lambdaNames) {
        for (String name : lambdaNames) {
            MethodNode mn = findPerBoneLambda(cn, name);
            if (mn == null) {
                throw new IllegalStateException("Missing PerBoneRender lambda " + name + " in " + cn.name);
            }
            if (!isLambdaPatched(mn)) {
                wrapLambdaWithPivotUndo(cn, mn);
            }
        }
    }

    private static void wrapLambdaWithPivotUndo(ClassNode cn, MethodNode mn) {
        if ((mn.access & Opcodes.ACC_STATIC) != 0) {
            throw new IllegalStateException("Expected non-static PerBoneRender lambda: " + cn.name + "." + mn.name);
        }
        if (mn.tryCatchBlocks != null && !mn.tryCatchBlocks.isEmpty()) {
            throw new IllegalStateException("Unexpected try-catch in " + cn.name + "." + mn.name);
        }

        // Verify simple straight-line callback with single trailing RETURN and no internal branches/stores
        List<AbstractInsnNode> bodyInsns = new ArrayList<>();
        int returnCount = 0;
        AbstractInsnNode lastReal = null;
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof LabelNode || insn instanceof LineNumberNode || insn instanceof FrameNode) {
                continue;
            }
            if (insn instanceof JumpInsnNode || insn instanceof TableSwitchInsnNode || insn instanceof LookupSwitchInsnNode) {
                throw new IllegalStateException("Unexpected control flow in " + cn.name + "." + mn.name);
            }
            int op = insn.getOpcode();
            if (op >= Opcodes.ISTORE && op <= Opcodes.ASTORE) {
                throw new IllegalStateException("Unexpected local store in " + cn.name + "." + mn.name);
            }
            if (op == Opcodes.RETURN) {
                returnCount++;
            }
            lastReal = insn;
            bodyInsns.add(insn);
        }
        if (returnCount != 1 || lastReal == null || lastReal.getOpcode() != Opcodes.RETURN) {
            throw new IllegalStateException("Expected single trailing RETURN in " + cn.name + "." + mn.name);
        }

        // Compute argument local slots and F_FULL frame locals
        Type[] argTypes = Type.getArgumentTypes(mn.desc);
        if (argTypes.length < 3) {
            throw new IllegalStateException("Too few args on " + cn.name + "." + mn.name + mn.desc);
        }
        List<Object> frameLocals = new ArrayList<>();
        frameLocals.add(cn.name);
        int slot = 1;
        int rpiSlot = -1;
        int boneSlot = -1;
        for (int i = 0; i < argTypes.length; i++) {
            Type t = argTypes[i];
            if (i == argTypes.length - 3) {
                rpiSlot = slot;
            } else if (i == argTypes.length - 2) {
                boneSlot = slot;
            }
            frameLocals.add(asmFrameType(t));
            slot += t.getSize();
        }
        if (rpiSlot < 0 || boneSlot < 0) {
            throw new IllegalStateException("Failed to locate RenderPassInfo/GeoBone slots on " + cn.name + "." + mn.name);
        }
        int psSlot = slot;
        int exSlot = slot + 1;
        frameLocals.add(POSE_STACK);

        // Detach body instructions (excluding trailing RETURN)
        List<AbstractInsnNode> detachedBody = new ArrayList<>(bodyInsns.size() - 1);
        for (int i = 0; i < bodyInsns.size() - 1; i++) {
            AbstractInsnNode n = bodyInsns.get(i);
            mn.instructions.remove(n);
            detachedBody.add(n);
        }
        mn.instructions.clear();
        mn.localVariables = null;

        LabelNode lTryStart = new LabelNode();
        LabelNode lTryEnd = new LabelNode();
        LabelNode lCatch = new LabelNode();

        InsnList insns = mn.instructions;
        // PoseStack ps = renderPassInfo.poseStack();
        insns.add(new VarInsnNode(Opcodes.ALOAD, rpiSlot));
        insns.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, RENDER_PASS_INFO, "poseStack", "()L" + POSE_STACK + ";", false));
        insns.add(new VarInsnNode(Opcodes.ASTORE, psSlot));

        // ps.pushPose();
        insns.add(new VarInsnNode(Opcodes.ALOAD, psSlot));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, POSE_STACK, "pushPose", "()V", false));

        // try {
        insns.add(lTryStart);
        // bone.translateAwayFromPivotPoint(ps);
        insns.add(new VarInsnNode(Opcodes.ALOAD, boneSlot));
        insns.add(new VarInsnNode(Opcodes.ALOAD, psSlot));
        insns.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, GEO_BONE, "translateAwayFromPivotPoint", "(L" + POSE_STACK + ";)V", false));

        // original callback body
        for (AbstractInsnNode n : detachedBody) {
            insns.add(n);
        }
        insns.add(lTryEnd);

        // ps.popPose(); return;
        insns.add(new VarInsnNode(Opcodes.ALOAD, psSlot));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, POSE_STACK, "popPose", "()V", false));
        insns.add(new InsnNode(Opcodes.RETURN));

        // catch (Throwable ex) { ps.popPose(); throw ex; }
        insns.add(lCatch);
        insns.add(new FrameNode(
                Opcodes.F_FULL,
                frameLocals.size(),
                frameLocals.toArray(),
                1,
                new Object[] { "java/lang/Throwable" }));
        insns.add(new VarInsnNode(Opcodes.ASTORE, exSlot));
        insns.add(new VarInsnNode(Opcodes.ALOAD, psSlot));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, POSE_STACK, "popPose", "()V", false));
        insns.add(new VarInsnNode(Opcodes.ALOAD, exSlot));
        insns.add(new InsnNode(Opcodes.ATHROW));

        mn.tryCatchBlocks = new ArrayList<>();
        mn.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, null));
    }

    private static Object asmFrameType(Type t) {
        return switch (t.getSort()) {
            case Type.BOOLEAN, Type.BYTE, Type.CHAR, Type.SHORT, Type.INT -> Opcodes.INTEGER;
            case Type.FLOAT -> Opcodes.FLOAT;
            case Type.LONG -> Opcodes.LONG;
            case Type.DOUBLE -> Opcodes.DOUBLE;
            case Type.OBJECT, Type.ARRAY -> t.getInternalName();
            default -> throw new IllegalStateException("Unsupported type sort: " + t);
        };
    }

    private static boolean hasMethodCall(MethodNode mn, int opcode, String owner, String name, String desc) {
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn.getOpcode() == opcode && insn instanceof MethodInsnNode m
                    && m.owner.equals(owner) && m.name.equals(name) && m.desc.equals(desc)) {
                return true;
            }
        }
        return false;
    }

    private static ClassNode readClass(byte[] raw) {
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, 0);
        return cn;
    }

    private static byte[] writeAndVerify(ClassNode cn) throws Exception {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();

        ClassNode checkNode = new ClassNode();
        new ClassReader(out).accept(new CheckClassAdapter(checkNode, true), 0);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode m : checkNode.methods) {
            analyzer.analyze(checkNode.name, m);
        }
        return out;
    }

    private static byte[] readEntry(ZipFile zf, String name) throws IOException {
        ZipEntry ze = zf.getEntry(name);
        if (ze == null) {
            return null;
        }
        try (InputStream is = zf.getInputStream(ze)) {
            return is.readAllBytes();
        }
    }

    private static boolean isSignatureFile(String name) {
        String up = name.toUpperCase(Locale.ROOT);
        if (!up.startsWith("META-INF/")) {
            return false;
        }
        String rest = up.substring("META-INF/".length());
        if (rest.indexOf('/') >= 0) {
            return false;
        }
        return rest.endsWith(".SF") || rest.endsWith(".RSA") || rest.endsWith(".DSA") || rest.endsWith(".EC");
    }

    private static void rewriteJar(Path jarPath, Map<String, byte[]> replacements) throws IOException {
        Path tmp = Files.createTempFile(jarPath.getParent(), ".pointblank-p3r-", ".jar.tmp");
        try {
            byte[] buf = new byte[IO_BUF];
            Set<String> written = new HashSet<>();
            try (ZipFile zf = new ZipFile(jarPath.toFile());
                 ZipOutputStream zos = new ZipOutputStream(new BufferedOutputStream(Files.newOutputStream(tmp)))) {
                Enumeration<? extends ZipEntry> en = zf.entries();
                while (en.hasMoreElements()) {
                    ZipEntry in = en.nextElement();
                    String name = in.getName();
                    if (isSignatureFile(name) || !written.add(name)) {
                        continue;
                    }
                    byte[] replaced = replacements.get(name);
                    if (replaced != null) {
                        writeDeflatedEntry(zos, name, replaced);
                        continue;
                    }
                    if (in.isDirectory() || name.endsWith(".jar")) {
                        byte[] raw;
                        try (InputStream is = zf.getInputStream(in)) {
                            raw = is.readAllBytes();
                        }
                        writeStoredEntry(zos, name, raw, in.getTime());
                    } else {
                        ZipEntry out = new ZipEntry(name);
                        out.setMethod(ZipEntry.DEFLATED);
                        if (in.getTime() != -1L) {
                            out.setTime(in.getTime());
                        }
                        zos.putNextEntry(out);
                        try (InputStream is = zf.getInputStream(in)) {
                            int r;
                            while ((r = is.read(buf)) != -1) {
                                zos.write(buf, 0, r);
                            }
                        }
                        zos.closeEntry();
                    }
                }
                for (Map.Entry<String, byte[]> e : replacements.entrySet()) {
                    if (written.add(e.getKey())) {
                        writeDeflatedEntry(zos, e.getKey(), e.getValue());
                    }
                }
            }
            verifyZip(tmp);
            replaceAtomicWithRetry(tmp, jarPath);
        } finally {
            Files.deleteIfExists(tmp);
        }
    }

    private static void writeDeflatedEntry(ZipOutputStream zos, String name, byte[] data) throws IOException {
        ZipEntry out = new ZipEntry(name);
        out.setMethod(ZipEntry.DEFLATED);
        out.setTimeLocal(FIXED_TIME);
        zos.putNextEntry(out);
        zos.write(data);
        zos.closeEntry();
    }

    private static void writeStoredEntry(ZipOutputStream zos, String name, byte[] data, long time) throws IOException {
        ZipEntry out = new ZipEntry(name);
        out.setMethod(ZipEntry.STORED);
        out.setSize(data.length);
        out.setCompressedSize(data.length);
        CRC32 crc = new CRC32();
        crc.update(data);
        out.setCrc(crc.getValue());
        if (time != -1L) {
            out.setTime(time);
        } else {
            out.setTimeLocal(FIXED_TIME);
        }
        zos.putNextEntry(out);
        zos.write(data);
        zos.closeEntry();
    }

    private static void verifyZip(Path jarPath) throws IOException {
        try (ZipFile zf = new ZipFile(jarPath.toFile())) {
            Enumeration<? extends ZipEntry> en = zf.entries();
            byte[] buf = new byte[8192];
            while (en.hasMoreElements()) {
                ZipEntry ze = en.nextElement();
                if (ze.getName().endsWith(".jar") && ze.getMethod() != ZipEntry.STORED) {
                    throw new IOException("Nested JiJ must be ZIP_STORED: " + ze.getName());
                }
                try (InputStream is = zf.getInputStream(ze)) {
                    while (is.read(buf) != -1) {
                        // verify CRC
                    }
                }
            }
        }
    }

    private static void replaceAtomicWithRetry(Path src, Path dst) throws IOException {
        IOException last = null;
        for (int i = 0; i < 6; i++) {
            try {
                Files.move(src, dst, StandardCopyOption.REPLACE_EXISTING, StandardCopyOption.ATOMIC_MOVE);
                return;
            } catch (AtomicMoveNotSupportedException e) {
                Files.move(src, dst, StandardCopyOption.REPLACE_EXISTING);
                return;
            } catch (IOException e) {
                last = e;
                try {
                    Thread.sleep(150L);
                } catch (InterruptedException ie) {
                    Thread.currentThread().interrupt();
                    throw e;
                }
            }
        }
        throw last;
    }
}
"""


def find_executable(candidates: tuple[str, ...], fallback_name: str) -> str:
    for cand in candidates:
        if cand and os.path.isfile(cand):
            return cand
    found = shutil.which(fallback_name)
    if found:
        return found
    raise FileNotFoundError(f"Could not locate {fallback_name} executable")


def collect_asm_jars(asm_dir: Path | None) -> list[str]:
    roots: list[Path] = []
    if asm_dir is not None:
        roots.append(asm_dir)
    for p in _default_asm_roots():
        if p.exists():
            roots.append(p)
    wanted = ("asm-", "asm-tree-", "asm-util-", "asm-analysis-", "asm-commons-")
    best: dict[str, Path] = {}
    for root in roots:
        for jar in root.rglob("*.jar"):
            name = jar.name
            if name.endswith("-sources.jar") or name.endswith("-javadoc.jar"):
                continue
            for prefix in wanted:
                if name.startswith(prefix):
                    rest = name[len(prefix) :]
                    if rest and rest[0].isdigit():
                        prev = best.get(prefix)
                        if prev is None or name > prev.name:
                            best[prefix] = jar
                        break
    missing = [w for w in ("asm-", "asm-tree-", "asm-util-", "asm-analysis-") if w not in best]
    if missing:
        raise FileNotFoundError(f"Missing OW2 ASM jars ({', '.join(missing)}) under {roots}")
    return [str(p) for p in best.values()]


def verify_zip_python(jar_path: Path) -> None:
    with zipfile.ZipFile(jar_path, "r") as zf:
        bad = zf.testzip()
        if bad is not None:
            raise RuntimeError(f"Corrupt ZIP entry in {jar_path}: {bad}")
        for info in zf.infolist():
            if info.filename.endswith(".jar") and info.compress_type != zipfile.ZIP_STORED:
                raise RuntimeError(f"Nested JAR is not ZIP_STORED in {jar_path}: {info.filename}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Apply or check MC 26.4 PointBlank GeckoLib RenderUtil.transformToBone conflict fix."
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--apply", action="store_true", help="Apply patch to mods directory.")
    mode.add_argument("--check", action="store_true", help="Check whether patch is applied.")
    parser.add_argument("mods_dir", type=Path, help=f"Directory containing {POINTBLANK_JAR}.")
    parser.add_argument("--asm-dir", type=Path, default=None, help="Optional directory containing OW2 ASM 9.x jars.")
    args = parser.parse_args(argv)

    mods_dir = args.mods_dir.resolve()
    if not (mods_dir / POINTBLANK_JAR).is_file():
        print(f"ERROR: missing {mods_dir / POINTBLANK_JAR}", file=sys.stderr)
        return 1

    try:
        java_exe = find_executable(_default_java_candidates("java"), "java")
        javac_exe = find_executable(_default_java_candidates("javac"), "javac")
        asm_jars = collect_asm_jars(args.asm_dir)
    except Exception as exc:
        print(f"TOOLING_ERROR: {exc}", file=sys.stderr)
        return 2

    cp = os.pathsep.join(asm_jars)
    with tempfile.TemporaryDirectory(prefix="oalgo_p3r_pb_") as td:
        td_path = Path(td)
        src = td_path / "SwarmP3rPointBlankRenderUtilPatcher.java"
        src.write_text(JAVA_PATCHER_SOURCE.lstrip("\n"), encoding="utf-8", newline="\n")
        comp = subprocess.run(
            [javac_exe, "-cp", cp, "-d", str(td_path), str(src)],
            capture_output=True,
            text=True,
        )
        if comp.returncode != 0:
            print("JAVAC_ERROR:", comp.stderr, file=sys.stderr)
            return 2

        run_cp = os.pathsep.join([str(td_path), cp])
        action = "check" if args.check else "apply"
        proc = subprocess.run(
            [java_exe, "-cp", run_cp, "SwarmP3rPointBlankRenderUtilPatcher", action, str(mods_dir)],
            capture_output=True,
            text=True,
        )
        if proc.stdout:
            print(proc.stdout.rstrip())
        if proc.stderr:
            print(proc.stderr.rstrip(), file=sys.stderr)
        if proc.returncode != 0:
            return proc.returncode

    if args.apply:
        verify_zip_python(mods_dir / POINTBLANK_JAR)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
