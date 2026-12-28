#!/usr/bin/env python3
"""Server Deep Bottleneck & Bug Hunt (Slice A-4, MC 26.4 / NeoForge 26.4.0.32-beta):
Tech & Logistics BlockEntity / Transfer / Tick patcher.

Deterministic, idempotent --check / --apply OW2 ASM 9.x patcher covering 8 JARs:
  - AE2-Suite-26.4.jar
  - Mekanism-Suite-26.4.jar
  - RefinedStorage-Suite-26.4.jar
  - ImmersiveEngineering-Suite-26.4.jar
  - EnderIO-Suite-26.4.jar
  - oritech-2.0.0-exp18.jar
  - Powah-26.4.0-alpha.jar
  - pneumaticcraft-repressurized-8.2.25+mc26.4.jar

Fixes applied:
  A. Nested NeoForge Transaction safety (all 8 JARs):
     Replace Transaction.openRoot() and ACONST_NULL + Transaction.open(TransactionContext)
     in non-test, non-close/commit production methods with
     Transaction.open(Transaction.getCurrentOpenedTransaction()).
     Matches NeoForge 26.4 convention (patch_xhbh_tech_logistics_26_4.py): prevents
     IllegalStateException crashes when pipes, conduits, buses, item strategies, or
     cross-mod energy/fluid/chemical transfers run inside an already-open transaction.

  B. Invalid BlockCapabilityCache.getCapability() crash guard (6 JARs):
     Verified in neoforge-26.4.0.32-beta-universal.jar: BlockCapabilityCache.getCapability()
     throws IllegalStateException("Do not call getCapability on an invalid cache or from
     the invalidation listener!") when !this.canQuery. Routes every unguarded 0-arg
     BlockCapabilityCache.getCapability() call through a per-class synthetic helper
     `oalgo$srvhh04SafeCapGet(BlockCapabilityCache)` returning null on null cache or ISE.

  C. Zero-alloc read-only Direction.values() / RelativeFace.values() caching (7 JARs):
     Replaces strictly verified read-only enhanced-for array clones inside hot server
     tick/transfer/neighbor methods with a per-class `private static final synthetic`
     cached array field initialized in `<clinit>` (eliminates per-tick heap allocations).

  D. Unloaded-chunk force-load guard (AE2-Suite-26.4.jar):
     `com/moakiee/ae2lt/logic/railgun/RailgunTerrainService.onServerTick`:
     Checks `level.isLoaded(pos)` before calling `level.getBlockState(pos)` on queued
     terrain destruction positions so unloaded chunks are skipped instead of force-loaded.

Every modified class is verified with OW2 ASM CheckClassAdapter + Analyzer<BasicValue>
(BasicVerifier) before writing, and JARs are rewritten atomically preserving entry order,
timestamps, attributes, and ZIP_STORED entries (including META-INF/jarjar/*.jar), with
signature stripping and testzip() verification.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import (
    atomic_replace,
    find_asm_jars,
    find_java_tools,
    is_signature_entry,
    verify_zip_integrity,
)

TARGET_JARS = (
    "AE2-Suite-26.4.jar",
    "Mekanism-Suite-26.4.jar",
    "RefinedStorage-Suite-26.4.jar",
    "ImmersiveEngineering-Suite-26.4.jar",
    "EnderIO-Suite-26.4.jar",
    "oritech-2.0.0-exp18.jar",
    "Powah-26.4.0-alpha.jar",
    "pneumaticcraft-repressurized-8.2.25+mc26.4.jar",
)
TARGET_SET = set(TARGET_JARS)

JAVA_PATCHER_SOURCE = r"""
import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.Enumeration;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.jar.JarEntry;
import java.util.jar.JarFile;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FieldInsnNode;
import org.objectweb.asm.tree.FieldNode;
import org.objectweb.asm.tree.FrameNode;
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.InsnNode;
import org.objectweb.asm.tree.IincInsnNode;
import org.objectweb.asm.tree.JumpInsnNode;
import org.objectweb.asm.tree.LabelNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.TryCatchBlockNode;
import org.objectweb.asm.tree.VarInsnNode;
import org.objectweb.asm.tree.analysis.Analyzer;
import org.objectweb.asm.tree.analysis.BasicValue;
import org.objectweb.asm.tree.analysis.BasicVerifier;
import org.objectweb.asm.util.CheckClassAdapter;

public final class PatchSrvhh04TechBe implements Opcodes {
    private static final String TX = "net/neoforged/neoforge/transfer/transaction/Transaction";
    private static final String TX_CTX = "net/neoforged/neoforge/transfer/transaction/TransactionContext";
    private static final String TX_OPEN_ROOT_DESC = "()L" + TX + ";";
    private static final String TX_OPEN_DESC = "(L" + TX_CTX + ";)L" + TX + ";";
    private static final String TX_GET_CUR_DESC = "()L" + TX_CTX + ";";

    private static final String BCC = "net/neoforged/neoforge/capabilities/BlockCapabilityCache";
    private static final String BCC_GET_DESC = "()Ljava/lang/Object;";
    private static final String SAFE_CAP_NAME = "oalgo$srvhh04SafeCapGet";
    private static final String SAFE_CAP_DESC = "(L" + BCC + ";)Ljava/lang/Object;";
    private static final String ISE = "java/lang/IllegalStateException";

    private static final String DIR = "net/minecraft/core/Direction";
    private static final String DIR_ARR = "[L" + DIR + ";";
    private static final String DIR_CACHE_FIELD = "oalgo$srvhh04Dirs";

    private static final String PNC_SMART_CHEST = "me/desht/pneumaticcraft/common/block/entity/utility/SmartChestBlockEntity";
    private static final String PNC_RELFACE = "me/desht/pneumaticcraft/common/block/entity/SideConfigurator$RelativeFace";
    private static final String PNC_RELFACE_ARR = "[L" + PNC_RELFACE + ";";
    private static final String PNC_RELFACE_FIELD = "oalgo$srvhh04RelFaces";

    private static final String AE2_RAILGUN = "com/moakiee/ae2lt/logic/railgun/RailgunTerrainService";
    private static final String SERVER_LEVEL = "net/minecraft/server/level/ServerLevel";
    private static final String BLOCK_POS = "net/minecraft/core/BlockPos";
    private static final String BLOCK_STATE = "net/minecraft/world/level/block/state/BlockState";

    private static boolean isExcludedTestClass(String name) {
        String l = name.toLowerCase(Locale.ROOT);
        return l.contains("/testplots/")
                || l.contains("/testworld/")
                || l.contains("/gametest/")
                || l.contains("/client/")
                || l.contains("/jei/")
                || l.contains("/emi/")
                || l.contains("/rei/");
    }

    private static boolean isExcludedTxMethod(String methodName) {
        String l = methodName.toLowerCase(Locale.ROOT);
        return l.contains("fromcommit")
                || l.equals("onclose")
                || l.equals("onrootcommit")
                || l.equals("close")
                || l.equals("commit")
                || l.equals("revert")
                || l.equals("abort");
    }

    private static boolean isHotDirMethod(String methodName) {
        if (methodName.equals("<init>") || methodName.equals("<clinit>")) return false;
        String ln = methodName.toLowerCase(Locale.ROOT);
        return ln.contains("tick") || ln.contains("update") || ln.contains("push")
                || ln.contains("pull") || ln.contains("transfer") || ln.contains("export")
                || ln.contains("import") || ln.contains("distribute") || ln.contains("emit")
                || ln.contains("work") || ln.contains("process") || ln.contains("scan")
                || ln.contains("neighbor") || ln.contains("neighbour") || ln.contains("check")
                || ln.contains("find") || ln.contains("collect") || ln.contains("get")
                || ln.contains("sync") || ln.contains("refresh") || ln.contains("recalc");
    }

    private static boolean isInTryCatch(MethodNode mn, AbstractInsnNode target) {
        if (mn.tryCatchBlocks == null || mn.tryCatchBlocks.isEmpty()) return false;
        int idx = mn.instructions.indexOf(target);
        for (TryCatchBlockNode tcb : mn.tryCatchBlocks) {
            if (tcb.type == null
                    || ISE.equals(tcb.type)
                    || "java/lang/Exception".equals(tcb.type)
                    || "java/lang/RuntimeException".equals(tcb.type)
                    || "java/lang/Throwable".equals(tcb.type)) {
                int s = mn.instructions.indexOf(tcb.start);
                int e = mn.instructions.indexOf(tcb.end);
                if (idx >= s && idx < e) return true;
            }
        }
        return false;
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        n = n.getNext();
        while (n != null && n.getOpcode() < 0) {
            n = n.getNext();
        }
        return n;
    }

    private static AbstractInsnNode prevReal(AbstractInsnNode n) {
        n = n.getPrevious();
        while (n != null && n.getOpcode() < 0) {
            n = n.getPrevious();
        }
        return n;
    }

    private static boolean hasJumpBetween(AbstractInsnNode from, AbstractInsnNode to) {
        AbstractInsnNode cur = from.getNext();
        while (cur != null && cur != to) {
            if (cur instanceof LabelNode) {
                return true;
            }
            cur = cur.getNext();
        }
        return false;
    }

    private static boolean isReadOnlyLocalArray(MethodNode mn, MethodInsnNode valuesCall) {
        AbstractInsnNode next = nextReal(valuesCall);
        if (!(next instanceof VarInsnNode store) || store.getOpcode() != ASTORE) {
            return false;
        }
        int slot = store.var;
        int storeCount = 0;
        int readCount = 0;
        for (AbstractInsnNode cur = mn.instructions.getFirst(); cur != null; cur = cur.getNext()) {
            if (cur instanceof VarInsnNode vi && vi.var == slot) {
                if (vi.getOpcode() == ASTORE) {
                    storeCount++;
                    if (storeCount > 1) return false;
                } else if (vi.getOpcode() == ALOAD) {
                    AbstractInsnNode use = nextReal(vi);
                    if (use == null) return false;
                    int op = use.getOpcode();
                    if (op == ARRAYLENGTH) {
                        readCount++;
                    } else if (op == ILOAD) {
                        AbstractInsnNode afterIdx = nextReal(use);
                        if (afterIdx != null && afterIdx.getOpcode() == AALOAD) {
                            readCount++;
                        } else {
                            return false;
                        }
                    } else {
                        return false;
                    }
                } else {
                    return false;
                }
            }
        }
        return storeCount == 1 && readCount > 0;
    }

    private static boolean isLabelTargeted(MethodNode mn, LabelNode lbl) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof JumpInsnNode ji && ji.label == lbl) return true;
        }
        return false;
    }

    private static boolean hasSafeCapHelper(ClassNode cn) {
        for (MethodNode mn : cn.methods) {
            if (SAFE_CAP_NAME.equals(mn.name) && SAFE_CAP_DESC.equals(mn.desc)) return true;
        }
        return false;
    }

    private static void ensureSafeCapHelper(ClassNode cn) {
        if (hasSafeCapHelper(cn)) return;
        MethodNode helper = new MethodNode(
                ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC,
                SAFE_CAP_NAME,
                SAFE_CAP_DESC,
                null,
                null);
        LabelNode tryStart = new LabelNode();
        LabelNode tryEnd = new LabelNode();
        LabelNode catchStart = new LabelNode();
        LabelNode notNull = new LabelNode();
        helper.tryCatchBlocks.add(new TryCatchBlockNode(tryStart, tryEnd, catchStart, ISE));
        InsnList il = helper.instructions;
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new JumpInsnNode(IFNONNULL, notNull));
        il.add(new InsnNode(ACONST_NULL));
        il.add(new InsnNode(ARETURN));
        il.add(notNull);
        il.add(new FrameNode(F_SAME, 0, null, 0, null));
        il.add(tryStart);
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, BCC, "getCapability", BCC_GET_DESC, false));
        il.add(tryEnd);
        il.add(new InsnNode(ARETURN));
        il.add(catchStart);
        il.add(new FrameNode(F_SAME1, 0, null, 1, new Object[]{ISE}));
        il.add(new InsnNode(POP));
        il.add(new InsnNode(ACONST_NULL));
        il.add(new InsnNode(ARETURN));
        cn.methods.add(helper);
    }

    private static boolean hasField(ClassNode cn, String name, String desc) {
        for (FieldNode fn : cn.fields) {
            if (name.equals(fn.name) && desc.equals(fn.desc)) return true;
        }
        return false;
    }

    private static void ensureStaticEnumArrayField(ClassNode cn, String fieldName, String enumOwner, String arrDesc) {
        if (!hasField(cn, fieldName, arrDesc)) {
            cn.fields.add(new FieldNode(
                    ACC_PRIVATE | ACC_STATIC | ACC_FINAL | ACC_SYNTHETIC,
                    fieldName,
                    arrDesc,
                    null,
                    null));
        }
        MethodNode clinit = null;
        for (MethodNode mn : cn.methods) {
            if ("<clinit>".equals(mn.name) && "()V".equals(mn.desc)) {
                clinit = mn;
                break;
            }
        }
        if (clinit == null) {
            clinit = new MethodNode(ACC_STATIC, "<clinit>", "()V", null, null);
            clinit.instructions.add(new MethodInsnNode(INVOKESTATIC, enumOwner, "values", "()" + arrDesc, false));
            clinit.instructions.add(new FieldInsnNode(PUTSTATIC, cn.name, fieldName, arrDesc));
            clinit.instructions.add(new InsnNode(RETURN));
            cn.methods.add(clinit);
            return;
        }
        // Check if already initialized in <clinit>
        for (AbstractInsnNode n = clinit.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == PUTSTATIC
                    && cn.name.equals(fi.owner) && fieldName.equals(fi.name) && arrDesc.equals(fi.desc)) {
                return;
            }
        }
        InsnList prefix = new InsnList();
        prefix.add(new MethodInsnNode(INVOKESTATIC, enumOwner, "values", "()" + arrDesc, false));
        prefix.add(new FieldInsnNode(PUTSTATIC, cn.name, fieldName, arrDesc));
        clinit.instructions.insert(prefix);
    }

    private static boolean patchRailgunIsLoaded(ClassNode cn, boolean apply) {
        MethodNode mn = null;
        for (MethodNode m : cn.methods) {
            if ("onServerTick".equals(m.name)
                    && "(Lnet/neoforged/neoforge/event/tick/ServerTickEvent$Post;)V".equals(m.desc)) {
                mn = m;
                break;
            }
        }
        if (mn == null) return false;
        // Check if already patched
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "isLoaded".equals(mi.name)
                    && ("(L" + BLOCK_POS + ";)Z").equals(mi.desc)) {
                return false;
            }
        }
        // Find: pollFirst -> checkcast BlockPos -> astore posVar -> aload levelVar -> aload posVar -> invokevirtual ServerLevel.getBlockState
        MethodInsnNode gbs = null;
        int levelVar = -1;
        int posVar = -1;
        AbstractInsnNode insertBefore = null;
        LabelNode loopHead = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == INVOKEVIRTUAL
                    && SERVER_LEVEL.equals(mi.owner)
                    && "getBlockState".equals(mi.name)
                    && ("(L" + BLOCK_POS + ";)L" + BLOCK_STATE + ";").equals(mi.desc)) {
                AbstractInsnNode a2 = prevReal(mi);
                AbstractInsnNode a1 = a2 != null ? prevReal(a2) : null;
                if (a1 instanceof VarInsnNode v1 && v1.getOpcode() == ALOAD
                        && a2 instanceof VarInsnNode v2 && v2.getOpcode() == ALOAD) {
                    gbs = mi;
                    levelVar = v1.var;
                    posVar = v2.var;
                    insertBefore = a1;
                    break;
                }
            }
        }
        if (gbs == null) return false;
        // Find nearest preceding loop head label that is target of an `iinc 2, -1; goto loopHead`
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof IincInsnNode ii && ii.var == 2 && ii.incr == -1) {
                AbstractInsnNode nxt = nextReal(ii);
                if (nxt instanceof JumpInsnNode ji && ji.getOpcode() == GOTO) {
                    loopHead = ji.label;
                    break;
                }
            }
        }
        if (loopHead == null) return false;
        if (!apply) return true;

        LabelNode loadedLbl = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(ALOAD, levelVar));
        guard.add(new VarInsnNode(ALOAD, posVar));
        guard.add(new MethodInsnNode(INVOKEVIRTUAL, SERVER_LEVEL, "isLoaded", "(L" + BLOCK_POS + ";)Z", false));
        guard.add(new JumpInsnNode(IFNE, loadedLbl));
        guard.add(new IincInsnNode(2, -1));
        guard.add(new JumpInsnNode(GOTO, loopHead));
        guard.add(loadedLbl);
        guard.add(new FrameNode(F_APPEND, 1, new Object[]{BLOCK_POS}, 0, null));
        mn.instructions.insertBefore(insertBefore, guard);
        // The original frame right after `state.isAir()` was F_APPEND [BlockPos, BlockState]
        // relative to loopHead; since `loadedLbl` already appended BlockPos, adjust it to
        // F_APPEND [BlockState] so the total local count stays identical for downstream F_CHOP.
        for (AbstractInsnNode n = gbs.getNext(); n != null; n = n.getNext()) {
            if (n instanceof FrameNode fn) {
                if (fn.type == F_APPEND && fn.local != null && fn.local.size() == 2
                        && BLOCK_POS.equals(fn.local.get(0)) && BLOCK_STATE.equals(fn.local.get(1))) {
                    fn.local = new ArrayList<>(List.of(BLOCK_STATE));
                }
                break;
            }
        }
        return true;
    }

    private static byte[] verifyAndWrite(ClassNode cn, boolean useComputeFrames) {
        ClassWriter cw = new ClassWriter(useComputeFrames ? (ClassWriter.COMPUTE_MAXS | ClassWriter.COMPUTE_FRAMES) : ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        ClassReader cr = new ClassReader(out);
        cr.accept(new CheckClassAdapter(new ClassWriter(0), false), 0);
        ClassNode vn = new ClassNode();
        cr.accept(vn, 0);
        for (MethodNode mn : vn.methods) {
            if ((mn.access & (ACC_ABSTRACT | ACC_NATIVE)) != 0) continue;
            if (mn.instructions == null || mn.instructions.size() == 0) continue;
            Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
            try {
                analyzer.analyze(vn.name, mn);
            } catch (Exception ex) {
                throw new IllegalStateException("BasicVerifier failed for " + vn.name + "." + mn.name + mn.desc + ": " + ex.getMessage(), ex);
            }
        }
        return out;
    }

    public static void main(String[] args) throws Exception {
        if (args.length < 3) {
            System.err.println("Usage: PatchSrvhh04TechBe <check|apply> <outDir> <jar...>");
            System.exit(2);
        }
        boolean apply = "apply".equals(args[0]);
        if (!apply && !"check".equals(args[0])) {
            System.err.println("Unknown mode: " + args[0]);
            System.exit(2);
        }
        Path outDir = Path.of(args[1]);
        int totalPending = 0;

        for (int i = 2; i < args.length; i++) {
            Path jarPath = Path.of(args[i]);
            String jarName = jarPath.getFileName().toString();
            int pendingTxRoot = 0, pendingTxNull = 0, pendingBcc = 0, pendingDirs = 0, pendingRel = 0, pendingRailgun = 0;
            int patchedClasses = 0;
            List<String> manifestLines = new ArrayList<>();
            Path jarOutDir = outDir.resolve(jarName);

            try (JarFile jf = new JarFile(jarPath.toFile())) {
                Enumeration<JarEntry> en = jf.entries();
                while (en.hasMoreElements()) {
                    JarEntry je = en.nextElement();
                    String entryName = je.getName();
                    if (!entryName.endsWith(".class") || entryName.startsWith("META-INF/")) continue;
                    String internalName = entryName.substring(0, entryName.length() - 6);
                    if (isExcludedTestClass(internalName)) continue;

                    byte[] raw;
                    try (InputStream in = jf.getInputStream(je)) {
                        raw = in.readAllBytes();
                    }
                    // Fast byte pre-filter? Parse directly — 24k classes takes ~1.5s total!
                    ClassNode cn = new ClassNode();
                    try {
                        new ClassReader(raw).accept(cn, 0);
                    } catch (Throwable t) {
                        continue;
                    }
                    if ((cn.access & ACC_INTERFACE) != 0) continue;

                    boolean classModified = false;
                    boolean needSafeCap = false;
                    boolean needDirCache = false;
                    boolean needRelFaceCache = false;
                    boolean isRailgun = AE2_RAILGUN.equals(cn.name);
                    boolean isSmartChest = PNC_SMART_CHEST.equals(cn.name);

                    if (isRailgun) {
                        if (patchRailgunIsLoaded(cn, apply)) {
                            pendingRailgun++;
                            classModified = true;
                        }
                    }

                    for (MethodNode mn : cn.methods) {
                        if (mn.instructions == null || mn.instructions.size() == 0) continue;
                        if ((mn.access & (ACC_ABSTRACT | ACC_NATIVE)) != 0) continue;
                        if (SAFE_CAP_NAME.equals(mn.name) && SAFE_CAP_DESC.equals(mn.desc)) continue;
                        if ("<clinit>".equals(mn.name)) continue;

                        boolean allowTx = !isExcludedTxMethod(mn.name);
                        boolean hotDir = isHotDirMethod(mn.name);
                        boolean smartChestTick = isSmartChest && "tickServer".equals(mn.name) && "()V".equals(mn.desc);

                        // Snapshot instructions since we may edit in place
                        AbstractInsnNode insn = mn.instructions.getFirst();
                        while (insn != null) {
                            AbstractInsnNode next = insn.getNext();
                            if (insn instanceof MethodInsnNode mi) {
                                // A1: Transaction.openRoot()
                                if (allowTx && mi.getOpcode() == INVOKESTATIC
                                        && TX.equals(mi.owner)
                                        && "openRoot".equals(mi.name)
                                        && TX_OPEN_ROOT_DESC.equals(mi.desc)) {
                                    pendingTxRoot++;
                                    if (apply) {
                                        mn.instructions.insertBefore(mi, new MethodInsnNode(
                                                INVOKESTATIC, TX, "getCurrentOpenedTransaction", TX_GET_CUR_DESC, false));
                                        mi.name = "open";
                                        mi.desc = TX_OPEN_DESC;
                                        classModified = true;
                                    }
                                }
                                // A2: ACONST_NULL + Transaction.open(TransactionContext)
                                else if (allowTx && mi.getOpcode() == INVOKESTATIC
                                        && TX.equals(mi.owner)
                                        && "open".equals(mi.name)
                                        && TX_OPEN_DESC.equals(mi.desc)) {
                                    AbstractInsnNode prev = prevReal(mi);
                                    if (prev != null && prev.getOpcode() == ACONST_NULL
                                            && !hasJumpBetween(prev, mi)) {
                                        pendingTxNull++;
                                        if (apply) {
                                            mn.instructions.set(prev, new MethodInsnNode(
                                                    INVOKESTATIC, TX, "getCurrentOpenedTransaction", TX_GET_CUR_DESC, false));
                                            classModified = true;
                                        }
                                    }
                                }
                                // B: Unguarded BlockCapabilityCache.getCapability()
                                else if (mi.getOpcode() == INVOKEVIRTUAL
                                        && BCC.equals(mi.owner)
                                        && "getCapability".equals(mi.name)
                                        && BCC_GET_DESC.equals(mi.desc)
                                        && !isInTryCatch(mn, mi)) {
                                    pendingBcc++;
                                    if (apply) {
                                        mn.instructions.set(mi, new MethodInsnNode(
                                                INVOKESTATIC, cn.name, SAFE_CAP_NAME, SAFE_CAP_DESC, false));
                                        needSafeCap = true;
                                        classModified = true;
                                    }
                                }
                                // C1: Read-only Direction.values() in hot methods
                                else if (hotDir && mi.getOpcode() == INVOKESTATIC
                                        && DIR.equals(mi.owner)
                                        && "values".equals(mi.name)
                                        && ("()" + DIR_ARR).equals(mi.desc)
                                        && isReadOnlyLocalArray(mn, mi)) {
                                    pendingDirs++;
                                    if (apply) {
                                        mn.instructions.set(mi, new FieldInsnNode(
                                                GETSTATIC, cn.name, DIR_CACHE_FIELD, DIR_ARR));
                                        needDirCache = true;
                                        classModified = true;
                                    }
                                }
                                // C2: Read-only SideConfigurator$RelativeFace.values() in SmartChestBlockEntity.tickServer
                                else if (smartChestTick && mi.getOpcode() == INVOKESTATIC
                                        && PNC_RELFACE.equals(mi.owner)
                                        && "values".equals(mi.name)
                                        && ("()" + PNC_RELFACE_ARR).equals(mi.desc)
                                        && isReadOnlyLocalArray(mn, mi)) {
                                    pendingRel++;
                                    if (apply) {
                                        mn.instructions.set(mi, new FieldInsnNode(
                                                GETSTATIC, cn.name, PNC_RELFACE_FIELD, PNC_RELFACE_ARR));
                                        needRelFaceCache = true;
                                        classModified = true;
                                    }
                                }
                            }
                            insn = next;
                        }
                    }

                    if (apply && classModified) {
                        if (needSafeCap) ensureSafeCapHelper(cn);
                        if (needDirCache) ensureStaticEnumArrayField(cn, DIR_CACHE_FIELD, DIR, DIR_ARR);
                        if (needRelFaceCache) ensureStaticEnumArrayField(cn, PNC_RELFACE_FIELD, PNC_RELFACE, PNC_RELFACE_ARR);
                        byte[] out = verifyAndWrite(cn, false);
                        Path dst = jarOutDir.resolve(entryName);
                        Files.createDirectories(dst.getParent());
                        Files.write(dst, out);
                        manifestLines.add(entryName);
                        patchedClasses++;
                    }
                }
            }

            int jarPending = pendingTxRoot + pendingTxNull + pendingBcc + pendingDirs + pendingRel + pendingRailgun;
            totalPending += jarPending;
            System.out.printf("%s: pending=%d (txRoot=%d txNull=%d bcc=%d dirCache=%d relFace=%d railgun=%d) classes=%d%n",
                    jarName, jarPending, pendingTxRoot, pendingTxNull, pendingBcc, pendingDirs, pendingRel, pendingRailgun, patchedClasses);
            if (apply && !manifestLines.isEmpty()) {
                Files.createDirectories(jarOutDir);
                Files.write(jarOutDir.resolve("_manifest.txt"), manifestLines);
            }
        }

        System.out.println("TOTAL_PENDING=" + totalPending);
        if (!apply) {
            System.exit(totalPending > 0 ? 1 : 0);
        }
    }
}
"""


def resolve_targets(raw_targets: list[str]) -> list[Path]:
    found: dict[str, Path] = {}
    for raw in raw_targets:
        p = Path(raw)
        if p.is_dir():
            for name in TARGET_JARS:
                cand = p / name
                if cand.is_file():
                    found[name] = cand.resolve()
        elif p.is_file():
            if p.name not in TARGET_SET:
                raise ValueError(f"Unsupported JAR argument: {p.name}")
            found[p.name] = p.resolve()
        else:
            raise FileNotFoundError(f"Path does not exist: {p}")
    if not found:
        raise FileNotFoundError("No target Slice A-4 JARs found in given paths.")
    return [found[name] for name in TARGET_JARS if name in found]


def rewrite_jar_preserving(jar_path: Path, replacements: dict[str, bytes]) -> None:
    tmp_path = jar_path.with_name(jar_path.name + ".srvhh04.tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(
            tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6
        ) as zout:
            seen: set[str] = set()
            for info in zin.infolist():
                if is_signature_entry(info.filename) or info.filename in seen:
                    continue
                seen.add(info.filename)
                data = replacements.get(info.filename)
                if data is None:
                    data = zin.read(info.filename)
                out_info = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                out_info.external_attr = info.external_attr
                out_info.internal_attr = info.internal_attr
                out_info.create_system = info.create_system
                out_info.comment = info.comment
                out_info.extra = info.extra
                if info.is_dir() or info.compress_type == zipfile.ZIP_STORED or (
                    info.filename.startswith("META-INF/jarjar/") and info.filename.endswith(".jar")
                ):
                    out_info.compress_type = zipfile.ZIP_STORED
                else:
                    out_info.compress_type = zipfile.ZIP_DEFLATED
                zout.writestr(out_info, data)
        verify_zip_integrity(tmp_path)
        atomic_replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Exit 0 if all sites patched, 1 if any pending.")
    mode.add_argument("--apply", action="store_true", help="Apply deterministic patches idempotently in place.")
    parser.add_argument("targets", nargs="+", help="Mods directory or explicit target JAR path(s).")
    parser.add_argument("--asm-dir", type=Path, default=None, help="Optional directory containing OW2 ASM 9.x JARs.")
    args = parser.parse_args(argv)

    try:
        jars = resolve_targets(args.targets)
        javac_exe, java_exe = find_java_tools()
        asm_jars = find_asm_jars(args.asm_dir)
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    cp_asm = os.pathsep.join(str(j) for j in asm_jars)
    with tempfile.TemporaryDirectory(prefix="srvhh04_") as td:
        tmp = Path(td)
        out_dir = tmp / "out"
        out_dir.mkdir(parents=True, exist_ok=True)
        src = tmp / "PatchSrvhh04TechBe.java"
        src.write_text(JAVA_PATCHER_SOURCE, encoding="utf-8", newline="\n")

        comp = subprocess.run(
            [javac_exe, "-cp", cp_asm, "-d", str(tmp), str(src)],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        if comp.returncode != 0:
            print("ERROR: Failed to compile PatchSrvhh04TechBe.java:\n" + comp.stdout, file=sys.stderr)
            return 2

        run_mode = "apply" if args.apply else "check"
        cmd = [java_exe, "-cp", f"{tmp}{os.pathsep}{cp_asm}", "PatchSrvhh04TechBe", run_mode, str(out_dir), *(str(j) for j in jars)]
        res = subprocess.run(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        if res.stdout:
            print(res.stdout, end="")
        if res.returncode != 0:
            return res.returncode

        if args.apply:
            for jar in jars:
                jar_out = out_dir / jar.name
                manifest = jar_out / "_manifest.txt"
                if not manifest.is_file():
                    continue
                entries = [line.strip() for line in manifest.read_text(encoding="utf-8").splitlines() if line.strip()]
                if not entries:
                    continue
                replacements = {e: (jar_out / e).read_bytes() for e in entries}
                rewrite_jar_preserving(jar, replacements)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
