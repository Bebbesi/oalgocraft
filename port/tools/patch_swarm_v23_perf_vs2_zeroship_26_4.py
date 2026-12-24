#!/usr/bin/env python3
"""
Idempotent OW2 ASM 9.x patcher eliminating Valkyrien Skies 2 zero-ship Render-thread overhead
(~3.5% Render-thread CPU when 0 ships are loaded in the world, #2878 / #2850 / #2864):

  VS2-Suite-26.4.jar:
  1. org/valkyrienskies/mod/mixin/client/renderer/MixinGameRenderer:
     - Adds `@Unique private boolean oalgo$didPreExtract;`.
     - At `preExtract`: sets `oalgo$didPreExtract = false` on entry; right after checking
       `shipWorld != null`, returns immediately when `((Collection) shipWorld.getLoadedShips()).isEmpty()`
       (skipping `updateRenderTransforms` and full `entitiesForRendering()` iteration every frame);
       otherwise sets `oalgo$didPreExtract = true` and runs normal VS2 logic.
     - At `postExtract`: returns immediately when `!this.oalgo$didPreExtract` (skipping the
       second full `entitiesForRendering()` iteration every frame with 0 ships, while guaranteeing
       restoration whenever `preExtract` ran).
  2. org/valkyrienskies/mod/common/entity/handling/VSEntityManager:
     - Adds `private static final ConcurrentHashMap oalgo$fastDefaults` checked before Guava
       `defaultHandlersCache.get(type, lambda)` in `getDefaultHandler(Entity)`, eliminating
       per-call `Callable` lambda allocation and Guava Cache segment overhead.
  3. org/valkyrienskies/mod/common/util/EntityDragger:
     - Reorders `isDraggable(Entity)` to check `entity instanceof IEntityDraggingInformationProvider`
       and `vs$shouldDrag()` BEFORE calling `VSEntityManager.isShipyardEntity(entity)`.

Uses OW2 ASM 9.x ClassWriter.COMPUTE_MAXS + explicit FrameNodes ONLY (never COMPUTE_FRAMES).
Preserves ZIP_STORED on all embedded META-INF/jars/*.jar entries.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
from pathlib import Path

VS2_DEFAULT = r"C:\oalgocraft\_build\merged-suites-v4\VS2-Suite-26.4.jar"

JAVA_TOOL_SRC = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;

public final class PatchVs2ZeroShip {
    private static final String MGR_OWNER = "org/valkyrienskies/mod/mixin/client/renderer/MixinGameRenderer";
    private static final String MGR_ENTRY = MGR_OWNER + ".class";
    private static final String MGR_FIELD = "oalgo$didPreExtract";

    private static final String VEM_OWNER = "org/valkyrienskies/mod/common/entity/handling/VSEntityManager";
    private static final String VEM_ENTRY = VEM_OWNER + ".class";
    private static final String VEM_CACHE_FIELD = "oalgo$fastDefaults";
    private static final String VEM_ORIG_NAME = "oalgo$origGetDefaultHandler";
    private static final String VEM_DESC = "(Lnet/minecraft/world/entity/Entity;)Lorg/valkyrienskies/mod/common/entity/handling/VSEntityHandler;";

    private static final String ED_OWNER = "org/valkyrienskies/mod/common/util/EntityDragger";
    private static final String ED_ENTRY = ED_OWNER + ".class";
    private static final String ED_MARKER = "OALGO$DRAG_REORDERED";

    public static void main(String[] args) throws Exception {
        if (args.length < 2) {
            System.err.println("Usage: PatchVs2ZeroShip <check|apply> <jarPath>");
            System.exit(2);
        }
        String mode = args[0];
        Path jarPath = Path.of(args[1]);
        if (!Files.isRegularFile(jarPath)) {
            System.err.println("JAR not found: " + jarPath);
            System.exit(2);
        }

        byte[] mgrOrig = readEntry(jarPath, MGR_ENTRY);
        byte[] vemOrig = readEntry(jarPath, VEM_ENTRY);
        byte[] edOrig = readEntry(jarPath, ED_ENTRY);
        if (mgrOrig == null || vemOrig == null || edOrig == null) {
            System.err.println("Target VS2 entry missing in JAR");
            System.exit(2);
        }

        boolean p1 = hasField(mgrOrig, MGR_FIELD);
        boolean p2 = hasField(vemOrig, VEM_CACHE_FIELD);
        boolean p3 = hasField(edOrig, ED_MARKER);
        boolean patched = p1 && p2 && p3;

        if ("check".equals(mode)) {
            System.out.println("VS2_ZEROSHIP_CHECK=" + (patched ? "UP_TO_DATE" : "NEEDS_PATCH"));
            System.exit(patched ? 0 : 1);
        }
        if (!"apply".equals(mode)) {
            System.err.println("Unknown mode: " + mode);
            System.exit(2);
        }
        if (patched) {
            System.out.println("VS2_ZEROSHIP_APPLY=ALREADY_UP_TO_DATE");
            System.exit(0);
        }

        Map<String, byte[]> updates = new LinkedHashMap<>();
        if (!p1) updates.put(MGR_ENTRY, patchMixinGameRenderer(mgrOrig));
        if (!p2) updates.put(VEM_ENTRY, patchVSEntityManager(vemOrig));
        if (!p3) updates.put(ED_ENTRY, patchEntityDragger(edOrig));

        rewriteJar(jarPath, updates);
        System.out.println("VS2_ZEROSHIP_APPLY=PATCHED");
    }

    private static byte[] readEntry(Path jarPath, String entryName) throws IOException {
        try (ZipFile zf = new ZipFile(jarPath.toFile())) {
            ZipEntry ze = zf.getEntry(entryName);
            if (ze == null) return null;
            try (InputStream in = zf.getInputStream(ze)) {
                return in.readAllBytes();
            }
        }
    }

    private static boolean hasField(byte[] bytes, String fieldName) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, ClassReader.SKIP_CODE);
        for (FieldNode f : cn.fields) {
            if (fieldName.equals(f.name)) return true;
        }
        return false;
    }

    private static void rewriteJar(Path jarPath, Map<String, byte[]> replacements) throws IOException {
        Path tmp = jarPath.resolveSibling(jarPath.getFileName().toString() + ".oalgo_tmp");
        try (ZipFile zf = new ZipFile(jarPath.toFile());
             ZipOutputStream zos = new ZipOutputStream(new BufferedOutputStream(Files.newOutputStream(tmp)))) {
            Enumeration<? extends ZipEntry> en = zf.entries();
            while (en.hasMoreElements()) {
                ZipEntry e = en.nextElement();
                ZipEntry outE = new ZipEntry(e.getName());
                outE.setTime(e.getTime());
                byte[] rep = replacements.get(e.getName());
                if (rep != null) {
                    zos.putNextEntry(outE);
                    zos.write(rep);
                    zos.closeEntry();
                } else {
                    if (e.getMethod() == ZipEntry.STORED) {
                        outE.setMethod(ZipEntry.STORED);
                        outE.setSize(e.getSize());
                        outE.setCompressedSize(e.getCompressedSize());
                        outE.setCrc(e.getCrc());
                    }
                    zos.putNextEntry(outE);
                    try (InputStream in = zf.getInputStream(e)) {
                        in.transferTo(zos);
                    }
                    zos.closeEntry();
                }
            }
        }
        Files.move(tmp, jarPath, StandardCopyOption.REPLACE_EXISTING, StandardCopyOption.ATOMIC_MOVE);
    }

    private static byte[] patchMixinGameRenderer(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);

        FieldNode f = new FieldNode(Opcodes.ACC_PRIVATE, MGR_FIELD, "Z", null, null);
        f.visibleAnnotations = new ArrayList<>(List.of(
                new AnnotationNode("Lorg/spongepowered/asm/mixin/Unique;")));
        cn.fields.add(f);

        boolean patchedPre = false;
        boolean patchedPost = false;

        for (MethodNode m : cn.methods) {
            if ("preExtract".equals(m.name)
                    && "(Lnet/minecraft/client/DeltaTracker;ZLorg/spongepowered/asm/mixin/injection/callback/CallbackInfo;)V".equals(m.desc)) {
                // 1. At method head: this.oalgo$didPreExtract = false;
                InsnList reset = new InsnList();
                reset.add(new VarInsnNode(Opcodes.ALOAD, 0));
                reset.add(new InsnNode(Opcodes.ICONST_0));
                reset.add(new FieldInsnNode(Opcodes.PUTFIELD, MGR_OWNER, MGR_FIELD, "Z"));
                m.instructions.insert(reset);

                // 2. Find `INVOKEINTERFACE DeltaTracker.getGameTimeDeltaPartialTick(Z)F` (right after `if (shipWorld == null) return;` and its F_APPEND frame!)
                // Insert right BEFORE `aload_1` preceding getGameTimeDeltaPartialTick:
                //   if (((Collection) shipWorld.getLoadedShips()).isEmpty()) return;
                //   this.oalgo$didPreExtract = true;
                for (AbstractInsnNode insn = m.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                    if (insn.getOpcode() == Opcodes.INVOKEINTERFACE && insn instanceof MethodInsnNode mi
                            && "net/minecraft/client/DeltaTracker".equals(mi.owner)
                            && "getGameTimeDeltaPartialTick".equals(mi.name)) {
                        // Walk back past `iconst_1` and `aload_1`
                        AbstractInsnNode p1 = mi.getPrevious(); // iconst_1
                        AbstractInsnNode p2 = p1 != null ? p1.getPrevious() : null; // aload_1
                        if (p2 instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == 1) {
                            LabelNode hasShips = new LabelNode();
                            InsnList gate = new InsnList();
                            gate.add(new VarInsnNode(Opcodes.ALOAD, 5)); // VsiClientShipWorld
                            gate.add(new MethodInsnNode(
                                    Opcodes.INVOKEINTERFACE,
                                    "org/valkyrienskies/core/internal/world/VsiClientShipWorld",
                                    "getLoadedShips",
                                    "()Lorg/valkyrienskies/core/internal/ships/VsiQueryableShipData;",
                                    true));
                            gate.add(new MethodInsnNode(
                                    Opcodes.INVOKEINTERFACE,
                                    "java/util/Collection",
                                    "isEmpty",
                                    "()Z",
                                    true));
                            gate.add(new JumpInsnNode(Opcodes.IFEQ, hasShips));
                            gate.add(new InsnNode(Opcodes.RETURN));
                            gate.add(hasShips);
                            gate.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
                            gate.add(new VarInsnNode(Opcodes.ALOAD, 0));
                            gate.add(new InsnNode(Opcodes.ICONST_1));
                            gate.add(new FieldInsnNode(Opcodes.PUTFIELD, MGR_OWNER, MGR_FIELD, "Z"));
                            m.instructions.insertBefore(p2, gate);
                            patchedPre = true;
                            break;
                        }
                    }
                }
            } else if ("postExtract".equals(m.name)
                    && "(Lnet/minecraft/client/DeltaTracker;ZLorg/spongepowered/asm/mixin/injection/callback/CallbackInfo;)V".equals(m.desc)) {
                LabelNode cont = new LabelNode();
                InsnList gate = new InsnList();
                gate.add(new VarInsnNode(Opcodes.ALOAD, 0));
                gate.add(new FieldInsnNode(Opcodes.GETFIELD, MGR_OWNER, MGR_FIELD, "Z"));
                gate.add(new JumpInsnNode(Opcodes.IFNE, cont));
                gate.add(new InsnNode(Opcodes.RETURN));
                gate.add(cont);
                gate.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
                m.instructions.insert(gate);
                patchedPost = true;
            }
        }

        if (!patchedPre || !patchedPost) {
            throw new IllegalStateException("Unexpected MixinGameRenderer shape: pre=" + patchedPre + " post=" + patchedPost);
        }

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    private static byte[] patchVSEntityManager(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);

        cn.fields.add(new FieldNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL,
                VEM_CACHE_FIELD,
                "Ljava/util/concurrent/ConcurrentHashMap;",
                null,
                null));

        // Initialize oalgo$fastDefaults in <clinit>
        for (MethodNode m : cn.methods) {
            if ("<clinit>".equals(m.name) && "()V".equals(m.desc)) {
                InsnList init = new InsnList();
                init.add(new TypeInsnNode(Opcodes.NEW, "java/util/concurrent/ConcurrentHashMap"));
                init.add(new InsnNode(Opcodes.DUP));
                init.add(new MethodInsnNode(
                        Opcodes.INVOKESPECIAL, "java/util/concurrent/ConcurrentHashMap", "<init>", "()V", false));
                init.add(new FieldInsnNode(
                        Opcodes.PUTSTATIC, VEM_OWNER, VEM_CACHE_FIELD, "Ljava/util/concurrent/ConcurrentHashMap;"));
                m.instructions.insert(init);
                break;
            }
        }

        // Rename getDefaultHandler -> oalgo$origGetDefaultHandler
        boolean found = false;
        for (MethodNode m : cn.methods) {
            if ("getDefaultHandler".equals(m.name) && VEM_DESC.equals(m.desc)) {
                m.name = VEM_ORIG_NAME;
                found = true;
                break;
            }
        }
        if (!found) {
            throw new IllegalStateException("getDefaultHandler not found in VSEntityManager");
        }

        // Add fast-path getDefaultHandler(Entity):
        //   EntityType<?> t = entity.getType();
        //   VSEntityHandler h = (VSEntityHandler) oalgo$fastDefaults.get(t);
        //   if (h != null) return h;
        //   h = this.oalgo$origGetDefaultHandler(entity);
        //   oalgo$fastDefaults.put(t, h);
        //   return h;
        MethodNode fast = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_FINAL, "getDefaultHandler", VEM_DESC, null, null);
        // locals: 0=this, 1=Entity, 2=EntityType, 3=VSEntityHandler
        LabelNode miss = new LabelNode();
        fast.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        fast.instructions.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/Entity", "getType", "()Lnet/minecraft/world/entity/EntityType;", false));
        fast.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));

        fast.instructions.add(new FieldInsnNode(
                Opcodes.GETSTATIC, VEM_OWNER, VEM_CACHE_FIELD, "Ljava/util/concurrent/ConcurrentHashMap;"));
        fast.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        fast.instructions.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, "java/util/concurrent/ConcurrentHashMap", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        fast.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "org/valkyrienskies/mod/common/entity/handling/VSEntityHandler"));
        fast.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
        fast.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        fast.instructions.add(new JumpInsnNode(Opcodes.IFNULL, miss));
        fast.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        fast.instructions.add(new InsnNode(Opcodes.ARETURN));

        fast.instructions.add(miss);
        fast.instructions.add(new FrameNode(
                Opcodes.F_APPEND, 2,
                new Object[] { "net/minecraft/world/entity/EntityType", "org/valkyrienskies/mod/common/entity/handling/VSEntityHandler" },
                0, null));
        fast.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        fast.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        fast.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, VEM_OWNER, VEM_ORIG_NAME, VEM_DESC, false));
        fast.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
        fast.instructions.add(new FieldInsnNode(
                Opcodes.GETSTATIC, VEM_OWNER, VEM_CACHE_FIELD, "Ljava/util/concurrent/ConcurrentHashMap;"));
        fast.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        fast.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        fast.instructions.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, "java/util/concurrent/ConcurrentHashMap", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
        fast.instructions.add(new InsnNode(Opcodes.POP));
        fast.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        fast.instructions.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(fast);

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    private static byte[] patchEntityDragger(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);

        cn.fields.add(new FieldNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL,
                ED_MARKER, "Z", null, Boolean.TRUE));

        boolean patched = false;
        for (MethodNode m : cn.methods) {
            if ("isDraggable".equals(m.name) && "(Lnet/minecraft/world/entity/Entity;)Z".equals(m.desc)) {
                m.instructions.clear();
                m.tryCatchBlocks.clear();
                m.localVariables = null;

                // Reorder: check instanceof IEntityDraggingInformationProvider && vs$shouldDrag() FIRST,
                // before expensive VSEntityManager.isShipyardEntity(entity)!
                LabelNode retFalse = new LabelNode();
                m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                m.instructions.add(new TypeInsnNode(Opcodes.INSTANCEOF, "org/valkyrienskies/mod/common/util/IEntityDraggingInformationProvider"));
                m.instructions.add(new JumpInsnNode(Opcodes.IFEQ, retFalse));
                m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                m.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "org/valkyrienskies/mod/common/util/IEntityDraggingInformationProvider"));
                m.instructions.add(new MethodInsnNode(
                        Opcodes.INVOKEINTERFACE, "org/valkyrienskies/mod/common/util/IEntityDraggingInformationProvider", "vs$shouldDrag", "()Z", true));
                m.instructions.add(new JumpInsnNode(Opcodes.IFEQ, retFalse));
                m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                m.instructions.add(new MethodInsnNode(
                        Opcodes.INVOKESTATIC, VEM_OWNER, "isShipyardEntity", "(Lnet/minecraft/world/entity/Entity;)Z", false));
                m.instructions.add(new JumpInsnNode(Opcodes.IFNE, retFalse));
                m.instructions.add(new InsnNode(Opcodes.ICONST_1));
                m.instructions.add(new InsnNode(Opcodes.IRETURN));

                m.instructions.add(retFalse);
                m.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
                m.instructions.add(new InsnNode(Opcodes.ICONST_0));
                m.instructions.add(new InsnNode(Opcodes.IRETURN));
                patched = true;
                break;
            }
        }
        if (!patched) {
            throw new IllegalStateException("isDraggable not found in EntityDragger");
        }

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }
}
"""


def find_jdk_bin() -> Path:
    candidates = [
        Path(os.environ.get("JAVA_HOME", "")) / "bin",
        Path(r"C:\Program Files\Eclipse Adoptium\jdk-25.0.5.10002-hotspot\bin"),
        Path(r"C:\oalgocraft\_build\jdk25\bin"),
    ]
    for c in candidates:
        if (c / "javac.exe").is_file() and (c / "java.exe").is_file():
            return c
    raise FileNotFoundError("JDK 25 javac/java not found")


def find_asm_cp() -> str:
    asm_dirs = [
        Path(r"C:\oalgocraft\_tech_lab_server\libraries\org\ow2\asm"),
        Path(r"C:\oalgocraft\_build\gradle-9.4.1\lib"),
    ]
    jars: list[str] = []
    for root in asm_dirs:
        if root.is_dir():
            for name in ("asm-9.", "asm-tree-9.", "asm-commons-9.", "asm-util-9.", "asm-analysis-9."):
                for p in sorted(root.rglob(f"{name}*.jar")):
                    if not p.name.endswith(("-sources.jar", "-javadoc.jar")):
                        jars.append(str(p))
                        break
        if len(jars) >= 2:
            break
    if len(jars) < 2:
        raise FileNotFoundError(f"OW2 ASM 9.x jars not found (found: {jars})")
    return os.pathsep.join(jars)


def main() -> int:
    parser = argparse.ArgumentParser(description="Patch VS2 zero-ship Render-thread fast-paths")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--check", action="store_true")
    group.add_argument("--apply", action="store_true")
    parser.add_argument("--jar", default=VS2_DEFAULT)
    args = parser.parse_args()

    mode = "check" if args.check else "apply"
    jdk_bin = find_jdk_bin()
    asm_cp = find_asm_cp()

    with tempfile.TemporaryDirectory(prefix="oalgo_vs2_zeroship_") as td:
        work_dir = Path(td)
        src = work_dir / "PatchVs2ZeroShip.java"
        src.write_text(JAVA_TOOL_SRC, encoding="utf-8")
        c = subprocess.run([str(jdk_bin / "javac.exe"), "-cp", asm_cp, str(src)], capture_output=True, text=True)
        if c.returncode != 0:
            print(c.stdout + c.stderr, file=sys.stderr)
            return 2
        r = subprocess.run(
            [str(jdk_bin / "java.exe"), "-cp", str(work_dir) + os.pathsep + asm_cp, "PatchVs2ZeroShip", mode, args.jar],
            capture_output=True,
            text=True,
        )
        if r.stdout.strip():
            print(r.stdout.strip())
        if r.stderr.strip():
            print(r.stderr.strip(), file=sys.stderr)
        return r.returncode


if __name__ == "__main__":
    raise SystemExit(main())
