#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for journeymap-neoforge-26.4-6.0.12.jar.

Fixes 7 interlocking JourneyMap 6.0.12 client map-persistence and texture-lifecycle bugs
that caused explored map regions to disappear after a short time and require rediscovery:

  1. RegionImageCache.<init>, initRegionImageSetsCache, updateTextures, clear:
     - Reduce auto-flush interval from 60s to 15s and pass force=true to flushToDiskAsync/flushToDisk
       so active exploration inside a 512x512 region cannot starve saving via the 10s timestamp guard.
     - Increase region cache TTL from 30s to 120s to avoid aggressive eviction/reload churn.
     - Await pending async writes (10s) at the start of clear() before closing NativeImages.
  2. RegionImageCache$1.onRemoval:
     - Call rimageSet.writeToDisk(true) instead of writeToDisk(false) before rimageSet.clear()
       so evicting a recently updated dirty region never drops unsaved exploration.
  3. DataCache.purge:
     - Call RegionImageCache.INSTANCE.flushToDisk(true) and awaitPendingWrites(10000L) before
       invalidating caches on dimension change / reset / SoftResetTask.
  4. JourneymapClient.stopMapping():
     - Delegate to stopMapping(false) (synchronous forced flush + awaitPendingWrites) instead of
       stopMapping(true), preventing DataCache.purge() from closing NativeImages before async writes.
  5. TextureCache.flush:
     - Call RegionImageCache.INSTANCE.awaitPendingWrites(10000L) between flushToDisk(true) and clear().
  6. RegionTexture.releaseAndClose & LodTexture.releaseAndClose:
     - Only call JmTextures.release(textureLocation) if JmTextures.getLoaded(textureLocation) == this;
       otherwise call this.close() directly so deferred RenderWrapper disposal cannot destroy a
       newly-reloaded live texture registered under the same Identifier.
  7. ImageHolder.writeImageToFile & finishPartialImageUpdates:
     - Replace bare Files.move with oalgo$moveReplaceWithRetry (8 retries with backoff + Files.copy
       fallback) to survive transient Windows NTFS sharing locks from concurrent tile readers.
     - Register newly explored regions in LodChainRegistry immediately in finishPartialImageUpdates().
  8. RegionTile.render & lambda$updateRegionTexture$0:
     - Allow defunct-tile reset for loadedLodLevel >= 0 when regionFuture == null (self-heals level 0).
     - Call notifyContentChanged() when lambda$updateRegionTexture$0 finishes reloading a RegionTexture.

Uses ClassReader.EXPAND_FRAMES, ClassWriter.COMPUTE_MAXS, Opcodes.F_NEW, CheckClassAdapter, and BasicVerifier.
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import find_asm_jars, find_java_tool, rewrite_jar_atomic, sha256_file, verify_zip_integrity

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\missing-mods-staged\journeymap-neoforge-26.4-6.0.12.jar")

TARGETS = [
    "journeymap/client/model/region/RegionImageCache.class",
    "journeymap/client/model/region/RegionImageCache$1.class",
    "journeymap/client/data/DataCache.class",
    "journeymap/client/JourneymapClient.class",
    "journeymap/client/texture/TextureCache.class",
    "journeymap/client/texture/RegionTexture.class",
    "journeymap/client/texture/LodTexture.class",
    "journeymap/client/model/region/ImageHolder.class",
    "journeymap/client/render/map/RegionTile.class",
]

JAVA_SOURCE = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchJMMapPersistence {
    static int pending = 0;
    static int already = 0;

    static boolean isMeta(AbstractInsnNode n) {
        return n instanceof LabelNode || n instanceof LineNumberNode || n instanceof FrameNode;
    }

    static AbstractInsnNode firstReal(InsnList list) {
        AbstractInsnNode n = list.getFirst();
        while (n != null && isMeta(n)) n = n.getNext();
        return n;
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        if (n == null) return null;
        n = n.getNext();
        while (n != null && isMeta(n)) n = n.getNext();
        return n;
    }

    static AbstractInsnNode prevReal(AbstractInsnNode n) {
        if (n == null) return null;
        n = n.getPrevious();
        while (n != null && isMeta(n)) n = n.getPrevious();
        return n;
    }

    static MethodNode reqMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (m.name.equals(name) && m.desc.equals(desc)) return m;
        }
        throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
    }

    static boolean hasMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (m.name.equals(name) && m.desc.equals(desc)) return true;
        }
        return false;
    }

    static boolean isLongConst(AbstractInsnNode n, long val) {
        if (n instanceof LdcInsnNode l && l.cst instanceof Long v) return v == val;
        if (val == 0L && n != null && n.getOpcode() == Opcodes.LCONST_0) return true;
        if (val == 1L && n != null && n.getOpcode() == Opcodes.LCONST_1) return true;
        return false;
    }

    static void bump(boolean isAlready) {
        if (isAlready) already++; else pending++;
    }

    static ClassNode readClass(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, ClassReader.EXPAND_FRAMES);
        return cn;
    }

    static byte[] writeAndVerify(ClassNode cn) throws Exception {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        ClassNode vcn = new ClassNode();
        new ClassReader(out).accept(new CheckClassAdapter(vcn, false), ClassReader.EXPAND_FRAMES);
        for (MethodNode m : vcn.methods) {
            if ((m.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0) continue;
            Analyzer<BasicValue> a = new Analyzer<>(new BasicVerifier());
            try {
                a.analyze(vcn.name, m);
            } catch (AnalyzerException e) {
                throw new IllegalStateException("BasicVerifier failed on " + vcn.name + "." + m.name + m.desc + ": " + e.getMessage(), e);
            }
        }
        return out;
    }

    // 1. RegionImageCache
    static boolean patchRegionImageCache(ClassNode cn, boolean checkOnly) {
        boolean changed = false;
        String owner = "journeymap/client/model/region/RegionImageCache";

        // 1a. <init>(String, int): flushFileIntervalSecs 60L -> 15L, textureCacheAgeSecs 30L -> 120L
        MethodNode init = reqMethod(cn, "<init>", "(Ljava/lang/String;I)V");
        boolean foundFlushField = false, foundAgeField = false;
        for (AbstractInsnNode n = init.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.PUTFIELD && owner.equals(fi.owner)) {
                if ("flushFileIntervalSecs".equals(fi.name) && "J".equals(fi.desc)) {
                    foundFlushField = true;
                    AbstractInsnNode prev = prevReal(fi);
                    if (isLongConst(prev, 15L)) {
                        bump(true);
                    } else if (isLongConst(prev, 60L)) {
                        bump(false);
                        if (!checkOnly) {
                            init.instructions.set(prev, new LdcInsnNode(15L));
                            changed = true;
                        }
                    } else {
                        throw new IllegalStateException("Unexpected flushFileIntervalSecs constant in RegionImageCache.<init>");
                    }
                } else if ("textureCacheAgeSecs".equals(fi.name) && "J".equals(fi.desc)) {
                    foundAgeField = true;
                    AbstractInsnNode prev = prevReal(fi);
                    if (isLongConst(prev, 120L)) {
                        bump(true);
                    } else if (isLongConst(prev, 30L)) {
                        bump(false);
                        if (!checkOnly) {
                            init.instructions.set(prev, new LdcInsnNode(120L));
                            changed = true;
                        }
                    } else {
                        throw new IllegalStateException("Unexpected textureCacheAgeSecs constant in RegionImageCache.<init>");
                    }
                }
            }
        }
        if (!foundFlushField || !foundAgeField) {
            throw new IllegalStateException("Missing interval/age fields in RegionImageCache.<init>");
        }

        // 1b. initRegionImageSetsCache: expireAfterAccess(30L, SECONDS) -> (120L, SECONDS)
        MethodNode initCache = reqMethod(cn, "initRegionImageSetsCache",
                "(Lcom/google/common/cache/CacheBuilder;)Lcom/google/common/cache/LoadingCache;");
        boolean foundExpire = false;
        for (AbstractInsnNode n = initCache.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "expireAfterAccess".equals(mi.name)
                    && "(JLjava/util/concurrent/TimeUnit;)Lcom/google/common/cache/CacheBuilder;".equals(mi.desc)) {
                foundExpire = true;
                AbstractInsnNode unitInsn = prevReal(mi);
                AbstractInsnNode durInsn = prevReal(unitInsn);
                if (isLongConst(durInsn, 120L)) {
                    bump(true);
                } else if (isLongConst(durInsn, 30L)) {
                    bump(false);
                    if (!checkOnly) {
                        initCache.instructions.set(durInsn, new LdcInsnNode(120L));
                        changed = true;
                    }
                } else {
                    throw new IllegalStateException("Unexpected expireAfterAccess duration in initRegionImageSetsCache");
                }
                break;
            }
        }
        if (!foundExpire) throw new IllegalStateException("Missing expireAfterAccess in initRegionImageSetsCache");

        // 1c. updateTextures(ZZ)V: 60L -> 15L, flushToDiskAsync(false)->(true), flushToDisk(false)->(true)
        MethodNode upd = reqMethod(cn, "updateTextures", "(ZZ)V");
        boolean foundToMillis = false, foundAsync = false, foundSync = false;
        for (AbstractInsnNode n = upd.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "java/util/concurrent/TimeUnit".equals(mi.owner)
                    && "toMillis".equals(mi.name) && "(J)J".equals(mi.desc)) {
                foundToMillis = true;
                AbstractInsnNode prev = prevReal(mi);
                if (isLongConst(prev, 15L)) {
                    bump(true);
                } else if (isLongConst(prev, 60L)) {
                    bump(false);
                    if (!checkOnly) {
                        upd.instructions.set(prev, new LdcInsnNode(15L));
                        changed = true;
                    }
                } else {
                    throw new IllegalStateException("Unexpected toMillis duration in RegionImageCache.updateTextures");
                }
            } else if (n instanceof MethodInsnNode mi && owner.equals(mi.owner)
                    && "flushToDiskAsync".equals(mi.name) && "(Z)V".equals(mi.desc)) {
                foundAsync = true;
                AbstractInsnNode prev = prevReal(mi);
                if (prev != null && prev.getOpcode() == Opcodes.ICONST_1) {
                    bump(true);
                } else if (prev != null && prev.getOpcode() == Opcodes.ICONST_0) {
                    bump(false);
                    if (!checkOnly) {
                        upd.instructions.set(prev, new InsnNode(Opcodes.ICONST_1));
                        changed = true;
                    }
                } else {
                    throw new IllegalStateException("Unexpected flushToDiskAsync arg in updateTextures");
                }
            } else if (n instanceof MethodInsnNode mi && owner.equals(mi.owner)
                    && "flushToDisk".equals(mi.name) && "(Z)V".equals(mi.desc)) {
                foundSync = true;
                AbstractInsnNode prev = prevReal(mi);
                if (prev != null && prev.getOpcode() == Opcodes.ICONST_1) {
                    bump(true);
                } else if (prev != null && prev.getOpcode() == Opcodes.ICONST_0) {
                    bump(false);
                    if (!checkOnly) {
                        upd.instructions.set(prev, new InsnNode(Opcodes.ICONST_1));
                        changed = true;
                    }
                } else {
                    throw new IllegalStateException("Unexpected flushToDisk arg in updateTextures");
                }
            }
        }
        if (!foundToMillis || !foundAsync || !foundSync) {
            throw new IllegalStateException("Missing expected calls in RegionImageCache.updateTextures");
        }

        // 1d. clear()V: prepend this.awaitPendingWrites(10000L)
        MethodNode clr = reqMethod(cn, "clear", "()V");
        AbstractInsnNode f1 = firstReal(clr.instructions);
        AbstractInsnNode f2 = nextReal(f1);
        AbstractInsnNode f3 = nextReal(f2);
        if (f1 instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == 0
                && isLongConst(f2, 10000L)
                && f3 instanceof MethodInsnNode mi && owner.equals(mi.owner)
                && "awaitPendingWrites".equals(mi.name) && "(J)V".equals(mi.desc)) {
            bump(true);
        } else {
            if (f1 == null) throw new IllegalStateException("Empty RegionImageCache.clear()");
            bump(false);
            if (!checkOnly) {
                InsnList ins = new InsnList();
                ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
                ins.add(new LdcInsnNode(10000L));
                ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, owner, "awaitPendingWrites", "(J)V", false));
                clr.instructions.insertBefore(f1, ins);
                changed = true;
            }
        }
        return changed;
    }

    // 2. RegionImageCache$1.onRemoval
    static boolean patchRegionImageCacheRemoval(ClassNode cn, boolean checkOnly) {
        MethodNode m = reqMethod(cn, "onRemoval", "(Lcom/google/common/cache/RemovalNotification;)V");
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && "journeymap/client/model/region/RegionImageSet".equals(mi.owner)
                    && "writeToDisk".equals(mi.name) && "(Z)I".equals(mi.desc)) {
                AbstractInsnNode prev = prevReal(mi);
                if (prev != null && prev.getOpcode() == Opcodes.ICONST_1) {
                    bump(true);
                    return false;
                } else if (prev != null && prev.getOpcode() == Opcodes.ICONST_0) {
                    bump(false);
                    if (!checkOnly) {
                        m.instructions.set(prev, new InsnNode(Opcodes.ICONST_1));
                        return true;
                    }
                    return false;
                }
                throw new IllegalStateException("Unexpected writeToDisk arg in RegionImageCache$1.onRemoval");
            }
        }
        throw new IllegalStateException("Missing writeToDisk in RegionImageCache$1.onRemoval");
    }

    // 3. DataCache.purge
    static boolean patchDataCache(ClassNode cn, boolean checkOnly) {
        MethodNode m = reqMethod(cn, "purge", "()V");
        String ric = "journeymap/client/model/region/RegionImageCache";
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && ric.equals(mi.owner)
                    && "flushToDisk".equals(mi.name) && "(Z)V".equals(mi.desc)) {
                AbstractInsnNode prev = prevReal(mi);
                AbstractInsnNode a1 = nextReal(mi);
                AbstractInsnNode a2 = nextReal(a1);
                AbstractInsnNode a3 = nextReal(a2);
                boolean hasAwait = a1 instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETSTATIC
                        && ric.equals(fi.owner) && "INSTANCE".equals(fi.name)
                        && isLongConst(a2, 10000L)
                        && a3 instanceof MethodInsnNode am && ric.equals(am.owner)
                        && "awaitPendingWrites".equals(am.name) && "(J)V".equals(am.desc);
                if (prev != null && prev.getOpcode() == Opcodes.ICONST_1 && hasAwait) {
                    bump(true);
                    return false;
                }
                if (prev == null || (prev.getOpcode() != Opcodes.ICONST_0 && prev.getOpcode() != Opcodes.ICONST_1)) {
                    throw new IllegalStateException("Unexpected flushToDisk arg in DataCache.purge");
                }
                bump(false);
                if (!checkOnly) {
                    if (prev.getOpcode() == Opcodes.ICONST_0) {
                        m.instructions.set(prev, new InsnNode(Opcodes.ICONST_1));
                    }
                    if (!hasAwait) {
                        InsnList ins = new InsnList();
                        ins.add(new FieldInsnNode(Opcodes.GETSTATIC, ric, "INSTANCE", "L" + ric + ";"));
                        ins.add(new LdcInsnNode(10000L));
                        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ric, "awaitPendingWrites", "(J)V", false));
                        m.instructions.insert(mi, ins);
                    }
                    return true;
                }
                return false;
            }
        }
        throw new IllegalStateException("Missing flushToDisk in DataCache.purge");
    }

    // 4. JourneymapClient.stopMapping()V
    static boolean patchJourneymapClient(ClassNode cn, boolean checkOnly) {
        MethodNode m = reqMethod(cn, "stopMapping", "()V");
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && "journeymap/client/JourneymapClient".equals(mi.owner)
                    && "stopMapping".equals(mi.name) && "(Z)V".equals(mi.desc)) {
                AbstractInsnNode prev = prevReal(mi);
                if (prev != null && prev.getOpcode() == Opcodes.ICONST_0) {
                    bump(true);
                    return false;
                } else if (prev != null && prev.getOpcode() == Opcodes.ICONST_1) {
                    bump(false);
                    if (!checkOnly) {
                        m.instructions.set(prev, new InsnNode(Opcodes.ICONST_0));
                        return true;
                    }
                    return false;
                }
                throw new IllegalStateException("Unexpected stopMapping(Z) arg in JourneymapClient.stopMapping()");
            }
        }
        throw new IllegalStateException("Missing stopMapping(Z) call in JourneymapClient.stopMapping()");
    }

    // 5. TextureCache.flush()V
    static boolean patchTextureCache(ClassNode cn, boolean checkOnly) {
        MethodNode m = reqMethod(cn, "flush", "()V");
        String ric = "journeymap/client/model/region/RegionImageCache";
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && ric.equals(mi.owner)
                    && "flushToDisk".equals(mi.name) && "(Z)V".equals(mi.desc)) {
                AbstractInsnNode a1 = nextReal(mi);
                AbstractInsnNode a2 = nextReal(a1);
                AbstractInsnNode a3 = nextReal(a2);
                boolean hasAwait = a1 instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETSTATIC
                        && ric.equals(fi.owner) && "INSTANCE".equals(fi.name)
                        && isLongConst(a2, 10000L)
                        && a3 instanceof MethodInsnNode am && ric.equals(am.owner)
                        && "awaitPendingWrites".equals(am.name) && "(J)V".equals(am.desc);
                if (hasAwait) {
                    bump(true);
                    return false;
                }
                bump(false);
                if (!checkOnly) {
                    InsnList ins = new InsnList();
                    ins.add(new FieldInsnNode(Opcodes.GETSTATIC, ric, "INSTANCE", "L" + ric + ";"));
                    ins.add(new LdcInsnNode(10000L));
                    ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ric, "awaitPendingWrites", "(J)V", false));
                    m.instructions.insert(mi, ins);
                    return true;
                }
                return false;
            }
        }
        throw new IllegalStateException("Missing flushToDisk in TextureCache.flush");
    }

    // 6. RegionTexture & LodTexture releaseAndClose()V
    static boolean patchTextureReleaseAndClose(ClassNode cn, boolean checkOnly) {
        MethodNode m = reqMethod(cn, "releaseAndClose", "()V");
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && "journeymap/client/texture/JmTextures".equals(mi.owner)
                    && "getLoaded".equals(mi.name)) {
                bump(true);
                return false;
            }
        }
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETFIELD
                    && cn.name.equals(fi.owner)
                    && "registeredWithTextureManager".equals(fi.name) && "Z".equals(fi.desc)) {
                AbstractInsnNode jump = nextReal(fi);
                if (jump instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFEQ) {
                    bump(false);
                    if (!checkOnly) {
                        InsnList ins = new InsnList();
                        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
                        ins.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "textureLocation",
                                "Lnet/minecraft/resources/Identifier;"));
                        ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "journeymap/client/texture/JmTextures",
                                "getLoaded",
                                "(Lnet/minecraft/resources/Identifier;)Lnet/minecraft/client/renderer/texture/TextureHandle;",
                                false));
                        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
                        ins.add(new JumpInsnNode(Opcodes.IF_ACMPNE, ji.label));
                        m.instructions.insert(ji, ins);
                        return true;
                    }
                    return false;
                }
            }
        }
        throw new IllegalStateException("Missing registeredWithTextureManager check in " + cn.name + ".releaseAndClose");
    }

    // 7. ImageHolder: writeImageToFile retry helper + finishPartialImageUpdates registerRegion
    static boolean patchImageHolder(ClassNode cn, boolean checkOnly) {
        boolean changed = false;
        String owner = "journeymap/client/model/region/ImageHolder";
        String moveHelper = "oalgo$moveReplaceWithRetry";
        String moveDesc = "(Ljava/nio/file/Path;Ljava/nio/file/Path;[Ljava/nio/file/CopyOption;)Ljava/nio/file/Path;";

        // 7a. writeImageToFile
        MethodNode wif = reqMethod(cn, "writeImageToFile", "()V");
        boolean wifAlready = false;
        MethodInsnNode filesMoveCall = null;
        for (AbstractInsnNode n = wif.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && owner.equals(mi.owner)
                    && moveHelper.equals(mi.name) && moveDesc.equals(mi.desc)) {
                wifAlready = true;
                break;
            }
            if (n instanceof MethodInsnNode mi && "java/nio/file/Files".equals(mi.owner)
                    && "move".equals(mi.name) && moveDesc.equals(mi.desc)) {
                filesMoveCall = mi;
                break;
            }
        }
        if (wifAlready) {
            bump(true);
        } else {
            if (filesMoveCall == null) {
                throw new IllegalStateException("Missing Files.move in ImageHolder.writeImageToFile");
            }
            bump(false);
            if (!checkOnly) {
                filesMoveCall.owner = owner;
                filesMoveCall.name = moveHelper;
                if (!hasMethod(cn, moveHelper, moveDesc)) {
                    cn.methods.add(buildMoveWithRetryHelper(moveHelper, moveDesc));
                }
                changed = true;
            }
        }

        // 7b. finishPartialImageUpdates -> registerRegion immediately
        String regHelper = "oalgo$registerRegionIfCoordsValid";
        String regDesc = "()V";
        MethodNode fpu = reqMethod(cn, "finishPartialImageUpdates", "()V");
        boolean fpuAlready = false;
        MethodInsnNode invLodsCall = null;
        for (AbstractInsnNode n = fpu.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && owner.equals(mi.owner)
                    && regHelper.equals(mi.name) && regDesc.equals(mi.desc)) {
                fpuAlready = true;
                break;
            }
            if (n instanceof MethodInsnNode mi && owner.equals(mi.owner)
                    && "invalidateLods".equals(mi.name) && "()V".equals(mi.desc)) {
                invLodsCall = mi;
            }
        }
        if (fpuAlready) {
            bump(true);
        } else {
            if (invLodsCall == null) {
                throw new IllegalStateException("Missing invalidateLods in ImageHolder.finishPartialImageUpdates");
            }
            bump(false);
            if (!checkOnly) {
                InsnList ins = new InsnList();
                ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
                ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, owner, regHelper, regDesc, false));
                fpu.instructions.insert(invLodsCall, ins);
                if (!hasMethod(cn, regHelper, regDesc)) {
                    cn.methods.add(buildRegisterRegionHelper(owner, regHelper, regDesc));
                }
                changed = true;
            }
        }
        return changed;
    }

    static MethodNode buildMoveWithRetryHelper(String name, String desc) {
        MethodNode m = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, name, desc, null,
                new String[]{"java/io/IOException"});
        LabelNode lLoop = new LabelNode();
        LabelNode lTryMove = new LabelNode();
        LabelNode lTryMoveEnd = new LabelNode();
        LabelNode lCatchMove = new LabelNode();
        LabelNode lTrySleep = new LabelNode();
        LabelNode lTrySleepEnd = new LabelNode();
        LabelNode lCatchSleep = new LabelNode();
        LabelNode lFallback = new LabelNode();
        LabelNode lTryCopy = new LabelNode();
        LabelNode lTryCopyEnd = new LabelNode();
        LabelNode lCatchCopy = new LabelNode();
        LabelNode lRethrow = new LabelNode();

        Object[] loopLocals = new Object[]{
            "java/nio/file/Path",
            "java/nio/file/Path",
            "[Ljava/nio/file/CopyOption;",
            "java/io/IOException",
            Opcodes.INTEGER
        };
        Object[] rethrowLocals = new Object[]{
            "java/nio/file/Path",
            "java/nio/file/Path",
            "[Ljava/nio/file/CopyOption;",
            "java/io/IOException",
            Opcodes.INTEGER,
            "java/io/IOException"
        };

        m.tryCatchBlocks.add(new TryCatchBlockNode(lTryMove, lTryMoveEnd, lCatchMove, "java/io/IOException"));
        m.tryCatchBlocks.add(new TryCatchBlockNode(lTrySleep, lTrySleepEnd, lCatchSleep, "java/lang/InterruptedException"));
        m.tryCatchBlocks.add(new TryCatchBlockNode(lTryCopy, lTryCopyEnd, lCatchCopy, "java/io/IOException"));

        InsnList il = m.instructions;
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3)); // last = null
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 4)); // attempt = 0

        il.add(lLoop);
        il.add(new FrameNode(Opcodes.F_NEW, loopLocals.length, loopLocals, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 8));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lFallback));

        il.add(lTryMove);
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/nio/file/Files", "move", desc, false));
        il.add(lTryMoveEnd);
        il.add(new InsnNode(Opcodes.ARETURN));

        il.add(lCatchMove);
        il.add(new FrameNode(Opcodes.F_NEW, loopLocals.length, loopLocals, 1, new Object[]{"java/io/IOException"}));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));

        il.add(lTrySleep);
        il.add(new LdcInsnNode(15L));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new InsnNode(Opcodes.I2L));
        il.add(new InsnNode(Opcodes.LMUL));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Thread", "sleep", "(J)V", false));
        il.add(lTrySleepEnd);
        il.add(new IincInsnNode(4, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

        il.add(lCatchSleep);
        il.add(new FrameNode(Opcodes.F_NEW, loopLocals.length, loopLocals, 1, new Object[]{"java/lang/InterruptedException"}));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Thread", "currentThread", "()Ljava/lang/Thread;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Thread", "interrupt", "()V", false));
        il.add(new JumpInsnNode(Opcodes.GOTO, lFallback));

        il.add(lFallback);
        il.add(new FrameNode(Opcodes.F_NEW, loopLocals.length, loopLocals, 0, new Object[]{}));
        il.add(lTryCopy);
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/nio/file/Files", "copy", desc, false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/nio/file/Files", "deleteIfExists", "(Ljava/nio/file/Path;)Z", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(lTryCopyEnd);
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new InsnNode(Opcodes.ARETURN));

        il.add(lCatchCopy);
        il.add(new FrameNode(Opcodes.F_NEW, loopLocals.length, loopLocals, 1, new Object[]{"java/io/IOException"}));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRethrow));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Throwable", "addSuppressed", "(Ljava/lang/Throwable;)V", false));

        il.add(lRethrow);
        il.add(new FrameNode(Opcodes.F_NEW, rethrowLocals.length, rethrowLocals, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new InsnNode(Opcodes.ATHROW));
        return m;
    }

    static MethodNode buildRegisterRegionHelper(String owner, String name, String desc) {
        MethodNode m = new MethodNode(Opcodes.ACC_PRIVATE, name, desc, null, null);
        LabelNode lRet = new LabelNode();
        InsnList il = m.instructions;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, owner, "parseRegionCoords", "()[I", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "journeymap/client/model/region/LodChainRegistry",
                "INSTANCE", "Ljourneymap/client/model/region/LodChainRegistry;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "mapType", "Ljourneymap/client/model/map/MapType;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IALOAD));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IALOAD));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "journeymap/client/model/region/LodChainRegistry",
                "registerRegion", "(Ljourneymap/client/model/map/MapType;II)V", false));
        il.add(lRet);
        il.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{owner, "[I"}, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.RETURN));
        return m;
    }

    // 8. RegionTile: render defunct reset for lod 0 + notifyContentChanged in lambda$updateRegionTexture$0
    static boolean patchRegionTile(ClassNode cn, boolean checkOnly) {
        boolean changed = false;
        String owner = "journeymap/client/render/map/RegionTile";

        // 8a. render(...) defunct tile reset
        MethodNode render = reqMethod(cn, "render",
                "(Lnet/minecraft/client/gui/GuiGraphicsExtractor;Lorg/joml/Matrix3x2fStack;Ljourneymap/api/v2/common/Context$UI;DDFLjourneymap/client/model/map/MapType;Lnet/minecraft/client/gui/GuiPipeline;)V");
        boolean foundDefunct = false;
        for (AbstractInsnNode n = render.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETFIELD
                    && owner.equals(fi.owner) && "loadedLodLevel".equals(fi.name) && "I".equals(fi.desc)) {
                AbstractInsnNode j1 = nextReal(fi);
                if (j1 instanceof JumpInsnNode ji1 && (ji1.getOpcode() == Opcodes.IFLE || ji1.getOpcode() == Opcodes.IFLT)) {
                    // Check if already patched: IFLT followed by aload_0; getfield regionFuture; ifnonnull; aload 12; ifnull
                    AbstractInsnNode k1 = nextReal(ji1);
                    AbstractInsnNode k2 = nextReal(k1);
                    AbstractInsnNode k3 = nextReal(k2);
                    AbstractInsnNode k4 = nextReal(k3);
                    if (ji1.getOpcode() == Opcodes.IFLT
                            && k1 instanceof VarInsnNode kv1 && kv1.getOpcode() == Opcodes.ALOAD && kv1.var == 0
                            && k2 instanceof FieldInsnNode kf && kf.getOpcode() == Opcodes.GETFIELD
                            && owner.equals(kf.owner) && "regionFuture".equals(kf.name)
                            && k3 instanceof JumpInsnNode kj && kj.getOpcode() == Opcodes.IFNONNULL
                            && k4 instanceof VarInsnNode kv4 && kv4.getOpcode() == Opcodes.ALOAD && kv4.var == 12) {
                        foundDefunct = true;
                        bump(true);
                        break;
                    }
                    // Unpatched: IFLE followed by aload 12; ifnull; aload 12; invokeinterface TileTexture.isDefunct
                    AbstractInsnNode m2 = nextReal(k1);
                    AbstractInsnNode m3 = nextReal(m2);
                    AbstractInsnNode m4 = nextReal(m3);
                    if (ji1.getOpcode() == Opcodes.IFLE
                            && k1 instanceof VarInsnNode v12a && v12a.getOpcode() == Opcodes.ALOAD && v12a.var == 12
                            && m2 instanceof JumpInsnNode jNull && jNull.getOpcode() == Opcodes.IFNULL
                            && m3 instanceof VarInsnNode v12b && v12b.getOpcode() == Opcodes.ALOAD && v12b.var == 12
                            && m4 instanceof MethodInsnNode miDef
                            && "journeymap/client/texture/TileTexture".equals(miDef.owner)
                            && "isDefunct".equals(miDef.name)) {
                        foundDefunct = true;
                        bump(false);
                        if (!checkOnly) {
                            ji1.setOpcode(Opcodes.IFLT);
                            InsnList ins = new InsnList();
                            ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
                            ins.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "regionFuture",
                                    "Ljava/util/concurrent/Future;"));
                            ins.add(new JumpInsnNode(Opcodes.IFNONNULL, ji1.label));
                            render.instructions.insert(ji1, ins);
                            changed = true;
                        }
                        break;
                    }
                }
            }
        }
        if (!foundDefunct) {
            throw new IllegalStateException("Missing defunct-tile branch in RegionTile.render");
        }

        // 8b. lambda$updateRegionTexture$0 -> call this.notifyContentChanged()
        MethodNode lam = reqMethod(cn, "lambda$updateRegionTexture$0",
                "(Ljourneymap/client/model/map/MapType;)Ljourneymap/client/texture/RegionTexture;");
        boolean lamAlready = false;
        MethodInsnNode addListenerCall = null;
        for (AbstractInsnNode n = lam.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && owner.equals(mi.owner)
                    && "notifyContentChanged".equals(mi.name) && "()V".equals(mi.desc)) {
                lamAlready = true;
                break;
            }
            if (n instanceof MethodInsnNode mi
                    && "journeymap/client/texture/RegionTexture".equals(mi.owner)
                    && "addListener".equals(mi.name)) {
                addListenerCall = mi;
            }
        }
        if (lamAlready) {
            bump(true);
        } else {
            if (addListenerCall == null) {
                throw new IllegalStateException("Missing addListener in RegionTile.lambda$updateRegionTexture$0");
            }
            bump(false);
            if (!checkOnly) {
                InsnList ins = new InsnList();
                ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
                ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, owner, "notifyContentChanged", "()V", false));
                lam.instructions.insert(addListenerCall, ins);
                changed = true;
            }
        }
        return changed;
    }

    public static void main(String[] args) throws Exception {
        boolean checkOnly = args[0].equals("check");
        Path work = Path.of(args[1]);
        int count = Integer.parseInt(args[2]);

        for (int i = 0; i < count; i++) {
            byte[] data = Files.readAllBytes(work.resolve("in_" + i + ".class"));
            ClassNode cn = readClass(data);
            boolean modified;
            switch (cn.name) {
                case "journeymap/client/model/region/RegionImageCache" -> modified = patchRegionImageCache(cn, checkOnly);
                case "journeymap/client/model/region/RegionImageCache$1" -> modified = patchRegionImageCacheRemoval(cn, checkOnly);
                case "journeymap/client/data/DataCache" -> modified = patchDataCache(cn, checkOnly);
                case "journeymap/client/JourneymapClient" -> modified = patchJourneymapClient(cn, checkOnly);
                case "journeymap/client/texture/TextureCache" -> modified = patchTextureCache(cn, checkOnly);
                case "journeymap/client/texture/RegionTexture",
                     "journeymap/client/texture/LodTexture" -> modified = patchTextureReleaseAndClose(cn, checkOnly);
                case "journeymap/client/model/region/ImageHolder" -> modified = patchImageHolder(cn, checkOnly);
                case "journeymap/client/render/map/RegionTile" -> modified = patchRegionTile(cn, checkOnly);
                default -> throw new IllegalStateException("Unexpected target class: " + cn.name);
            }
            if (!checkOnly && modified) {
                Files.write(work.resolve("out_" + i + ".class"), writeAndVerify(cn));
            }
        }
        System.out.println("RESULT pending=" + pending + " already=" + already);
    }
}
"""


def run_asm(jar_path: Path, check_only: bool) -> tuple[int, dict[str, bytes]]:
    asm_jars = find_asm_jars()
    asm_cp = ";".join(str(p) for p in asm_jars)
    javac = find_java_tool("javac")
    java = find_java_tool("java")
    with tempfile.TemporaryDirectory(prefix="jm_persist_") as td:
        work = Path(td)
        src = work / "PatchJMMapPersistence.java"
        src.write_text(JAVA_SOURCE, encoding="utf-8")
        r = subprocess.run([str(javac), "-cp", asm_cp, "-d", str(work), str(src)],
                           capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError(f"javac failed:\n{r.stderr}\n{r.stdout}")
        with zipfile.ZipFile(jar_path, "r") as zf:
            names = set(zf.namelist())
            missing = [t for t in TARGETS if t not in names]
            if missing:
                raise RuntimeError(f"PRECONDITION_MISMATCH: missing {missing} in {jar_path}")
            for i, target in enumerate(TARGETS):
                (work / f"in_{i}.class").write_bytes(zf.read(target))
        mode = "check" if check_only else "apply"
        r = subprocess.run(
            [str(java), "-cp", f"{work};{asm_cp}", "PatchJMMapPersistence", mode, str(work), str(len(TARGETS))],
            capture_output=True, text=True,
        )
        if r.returncode != 0:
            raise RuntimeError(f"PatchJMMapPersistence failed:\n{r.stderr}\n{r.stdout}")
        line = [ln for ln in r.stdout.splitlines() if ln.startswith("RESULT ")][-1]
        pending = int(dict(tok.split("=") for tok in line.split()[1:])["pending"])
        replacements: dict[str, bytes] = {}
        if not check_only:
            for i, target in enumerate(TARGETS):
                out_f = work / f"out_{i}.class"
                if out_f.exists():
                    replacements[target] = out_f.read_bytes()
        return pending, replacements


def check_jar(jar_path: Path) -> int:
    pending, _ = run_asm(jar_path, check_only=True)
    print(f"{'PATCHED' if pending == 0 else 'UNPATCHED'} {jar_path.name} (pending={pending})")
    return 0 if pending == 0 else 1


def apply_jar(jar_path: Path) -> int:
    _, replacements = run_asm(jar_path, check_only=False)
    if not replacements:
        print(f"ALREADY_PATCHED {jar_path.name}")
        return 0
    rewrite_jar_atomic(jar_path, replacements)
    verify_zip_integrity(jar_path)
    print(f"APPLIED {jar_path.name} (patched={len(replacements)}, sha256={sha256_file(jar_path)})")
    return 0


def self_test(jar_path: Path) -> int:
    with tempfile.TemporaryDirectory(prefix="jm_persist_st_") as td:
        tdir = Path(td)
        a, b, c = tdir / "a.jar", tdir / "b.jar", tdir / "neg.jar"
        shutil.copy2(jar_path, a)
        shutil.copy2(jar_path, b)
        rc1, chk, h1 = apply_jar(a), check_jar(a), sha256_file(a)
        rc2, h2 = apply_jar(a), sha256_file(a)
        apply_jar(b)
        hb = sha256_file(b)
        idem = (rc1 == 0 and rc2 == 0 and chk == 0 and h1 == h2)
        det = (h1 == hb)
        neg = False
        with zipfile.ZipFile(c, "w") as zout:
            zout.writestr("META-INF/MANIFEST.MF", "Manifest-Version: 1.0\n")
        try:
            check_jar(c)
        except RuntimeError as e:
            neg = "PRECONDITION_MISMATCH" in str(e)
        with zipfile.ZipFile(a, "r") as zf:
            tz = zf.testzip()
            bad_jij = [
                i.filename for i in zf.infolist()
                if i.filename.startswith("META-INF/jarjar/") and i.filename.endswith(".jar")
                and i.compress_type != zipfile.ZIP_STORED
            ]
        print(f"SELF_TEST IDEM={idem} DET={det} NEG={neg} testzip={tz} bad_jij={bad_jij} sha256={h1}")
        return 0 if (idem and det and neg and tz is None and not bad_jij) else 1


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true")
    g.add_argument("--apply", action="store_true")
    g.add_argument("--self-test", action="store_true")
    ap.add_argument("jar", nargs="?", type=Path, default=DEFAULT_JAR)
    args = ap.parse_args()
    if args.check:
        return check_jar(args.jar)
    if args.apply:
        return apply_jar(args.jar)
    return self_test(args.jar)


if __name__ == "__main__":
    sys.exit(main())
