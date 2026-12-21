r"""Swarm Phase 3r TaCZ bullet registration & sprint animation ASM patcher (MC 26.4).

Deterministic, idempotent --apply / --check patcher fixing TWO P1 TaCZ gameplay bugs in
`tacz-neoforge-26.4-1.2.0-hotfix2.jar`:

1. **Bug A — Rapid-fire / multi-pellet bullets not all registering on mobs:**
   - **Root cause A1 (`EntityKineticBullet.class` + missing `#minecraft:bypasses_cooldown` tag):**
     In MC 26.4, Mojang split `LivingEntity.damageCooldownTime` (checked and set to 20 ticks by
     `LivingEntity.hurtServer`) out from `Entity.invulnerableTime`. `EntityKineticBullet.tacAttackEntity`
     (2 sites) and `onHitEntity` (explosion site) only called `Entity.setInvulnerableTime(0)`, leaving
     `LivingEntity.damageCooldownTime = 20` untouched, and TaCZ's JAR lacked
     `data/minecraft/tags/damage_type/bypasses_cooldown.json`. Consequently:
       a) Within every 10-tick (500 ms) immunity window after a hit, all follow-up rapid-fire bullets
          and multi-pellet shotgun hits with `damage <= lastHurt` were dropped (`hurtServer -> false`).
       b) Even on a single bullet hit, `tacAttackEntity`'s second armor-piercing `hurt()` call was
          swallowed whenever `armorIgnore <= 0.5`.
   - **Fix A1:**
     - Add `oalgo$resetInvulnerableTime(Entity, int)` in `EntityKineticBullet` that zeroes BOTH
       `entity.setInvulnerableTime(ticks)` AND (when `entity instanceof LivingEntity`)
       `((LivingEntity) entity).damageCooldownTime = ticks`; invoke it at the explosion site in
       `onHitEntity` and before each positive-damage `hurt()` half in `tacAttackEntity` (also skipping
       redundant `0.0f` AP/non-AP halves so `armorIgnore == 0` doesn't double-knockback).
     - Add `data/minecraft/tags/damage_type/bypasses_cooldown.json` (`replace: false`) containing
       `tacz:bullet`, `tacz:bullet_ignore_armor`, `tacz:bullet_void`, `tacz:bullet_void_ignore_armor`.
   - **Root cause A2 (`HitboxHelper.class` — non-player mob hitbox `-5.0 * velocity` shift):**
     `HitboxHelper.getFixedBoundingBox` applied `boundingBox.move(velocity.multiply(-5.0, -5.0, -5.0))`
     unconditionally to EVERY entity, even though only `ServerPlayer` received the compensating
     `+SERVER_HITBOX_OFFSET` (`+3.0`). For regular mobs walking (`0.15 b/t`) or knocked upward by
     bullet #1 (`dy = +0.35`), `-5.0 * velocity` detached the mob's bullet hitbox completely from its
     body (up to 1.75 blocks underground!), causing follow-up shots to miss.
   - **Fix A2:**
     Add `HitboxHelper.oalgo$applyVelocityOffset(Entity, AABB, Vec3)`: preserve exact `-5.0 * velocity`
     behavior for `ServerPlayer`, ridden entities, and `ITargetEntity`; for regular mobs, replace the
     detaching `-5.0` shift with `boundingBox.expandTowards(-velocity.x, 0.0, -velocity.z)` so the
     mob's current body AABB always remains covered plus 1 tick of horizontal lag sweep.

2. **Bug B — First-person sprint & walk gun animation stuttering at 20 Hz:**
   - **Root cause (`GunAnimationStateContext.class`):**
     Both `default_state_machine.lua` and `default_state_machine_v2.lua` drive `run` and `walk`
     animation progress every render frame via `context:setAnimationProgress(track, (context:getWalkDist() % 2.0) / 2.0, true)`.
     When MC 26.4 removed `Entity.walkDist`/`walkDistO` in favor of `ClientAvatarEntity.avatarState().getInterpolatedWalkDistance(partialTick)`,
     the TaCZ 26.4 port substituted uninterpolated `Entity.moveDist` in `lambda$getWalkDist$0` and
     `lambda$anchorWalkDist$0`. Because `Entity.moveDist` only updates at 20 TPS (and lacks the `0.6f`
     walk-distance scale), `setAnimationProgress` snapped the animation backwards between ticks and
     jumped at 20 Hz while running 1.67x too fast.
   - **Fix B:**
     Add `GunAnimationStateContext.oalgo$readWalkDist(Entity)` returning
     `((ClientAvatarEntity) entity).avatarState().getInterpolatedWalkDistance(this.partialTicks)`
     when `entity instanceof ClientAvatarEntity` (falling back to `entity.moveDist` otherwise), and
     route both `lambda$getWalkDist$0` and `lambda$anchorWalkDist$0` through it.

Disjoint from `patch_swarm_p3r_tacz_26_4.py` (#188) and all prior `v1.0.15` TaCZ patches.
Preserves `ZIP_STORED` on all nested `META-INF/jarjar/*.jar` archives and directories.

Usage:
    python port/tools/patch_swarm_p3r_tacz_combat_sprint_26_4.py --apply <mods_dir> [--asm-dir <path>]
    python port/tools/patch_swarm_p3r_tacz_combat_sprint_26_4.py --check <mods_dir> [--asm-dir <path>]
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

TACZ_JAR = "tacz-neoforge-26.4-1.2.0-hotfix2.jar"
MARKER_ENTRY = "META-INF/oalgo-p3r-tacz-combat-sprint-26.4.marker"
BYPASSES_COOLDOWN_ENTRY = "data/minecraft/tags/damage_type/bypasses_cooldown.json"

_LOCAL = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local"))
_JAVA_HOME = Path(os.environ["JAVA_HOME"]) if os.environ.get("JAVA_HOME") else None
DEFAULT_JAVA_CANDIDATES: tuple[str, ...] = tuple(
    p
    for p in (
        str(_JAVA_HOME / "bin" / "java.exe") if _JAVA_HOME else None,
        str(_LOCAL / "OalgoCraft" / "_client" / "runtime" / "java-25" / "bin" / "java.exe"),
        r"C:\Program Files\Eclipse Adoptium\jdk-21.0.12.8-hotspot\bin\java.exe",
    )
    if p
)
DEFAULT_JAVAC_CANDIDATES: tuple[str, ...] = tuple(
    p
    for p in (
        str(_JAVA_HOME / "bin" / "javac.exe") if _JAVA_HOME else None,
        r"C:\Program Files\Eclipse Adoptium\jdk-21.0.12.8-hotspot\bin\javac.exe",
    )
    if p
)
DEFAULT_ASM_ROOTS: tuple[str, ...] = (
    str(Path.home() / ".gradle" / "caches" / "modules-2" / "files-2.1" / "org.ow2.asm"),
    str(_LOCAL / "OalgoCraft" / "_client" / "libraries" / "org" / "ow2" / "asm"),
)

JAVA_PATCHER_SOURCE = r"""
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.time.LocalDateTime;
import java.util.*;
import java.util.zip.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.util.CheckClassAdapter;

public final class SwarmP3rTaczCombatSprintPatcher {
    private static final String TACZ_JAR = "tacz-neoforge-26.4-1.2.0-hotfix2.jar";

    private static final String BULLET_CLASS = "com/tacz/guns/entity/EntityKineticBullet.class";
    private static final String BULLET_OWNER = "com/tacz/guns/entity/EntityKineticBullet";
    private static final String MULTIPART_OWNER = "com/tacz/guns/entity/EntityKineticBullet$MaybeMultipartEntity";
    private static final String RESET_HELPER = "oalgo$resetInvulnerableTime";
    private static final String RESET_HELPER_DESC = "(Lnet/minecraft/world/entity/Entity;I)V";

    private static final String HITBOX_CLASS = "com/tacz/guns/util/HitboxHelper.class";
    private static final String HITBOX_OWNER = "com/tacz/guns/util/HitboxHelper";
    private static final String HITBOX_HELPER = "oalgo$applyVelocityOffset";
    private static final String HITBOX_HELPER_DESC =
            "(Lnet/minecraft/world/entity/Entity;Lnet/minecraft/world/phys/AABB;Lnet/minecraft/world/phys/Vec3;)Lnet/minecraft/world/phys/AABB;";

    private static final String WALK_CLASS = "com/tacz/guns/client/animation/statemachine/GunAnimationStateContext.class";
    private static final String WALK_OWNER = "com/tacz/guns/client/animation/statemachine/GunAnimationStateContext";
    private static final String WALK_HELPER = "oalgo$readWalkDist";
    private static final String WALK_HELPER_DESC = "(Lnet/minecraft/world/entity/Entity;)F";

    private static final String BYPASSES_COOLDOWN_ENTRY = "data/minecraft/tags/damage_type/bypasses_cooldown.json";
    private static final byte[] BYPASSES_COOLDOWN_BYTES = (
            "{\n"
            + "  \"replace\": false,\n"
            + "  \"values\": [\n"
            + "    \"tacz:bullet\",\n"
            + "    \"tacz:bullet_ignore_armor\",\n"
            + "    \"tacz:bullet_void\",\n"
            + "    \"tacz:bullet_void_ignore_armor\"\n"
            + "  ]\n"
            + "}\n"
    ).getBytes(StandardCharsets.UTF_8);

    private static final String MARKER_ENTRY = "META-INF/oalgo-p3r-tacz-combat-sprint-26.4.marker";
    private static final byte[] MARKER_BYTES = "p3r-tacz-combat-sprint-26.4\n".getBytes(StandardCharsets.UTF_8);
    private static final LocalDateTime FIXED_TIME = LocalDateTime.of(2026, 1, 1, 0, 0, 0);
    private static final int IO_BUF = 65536;

    public static void main(String[] args) throws Exception {
        if (args.length != 2 || !(args[0].equals("apply") || args[0].equals("check"))) {
            System.err.println("Usage: SwarmP3rTaczCombatSprintPatcher <apply|check> <mods_dir>");
            System.exit(2);
        }
        boolean checkOnly = args[0].equals("check");
        Path modsDir = Paths.get(args[1]);
        Path jarPath = modsDir.resolve(TACZ_JAR);
        if (!Files.isRegularFile(jarPath)) {
            System.err.println("ERROR: missing " + jarPath);
            System.exit(1);
        }
        boolean ok = processTacz(jarPath, checkOnly);
        if (checkOnly) {
            System.out.println("CHECK_RESULT=" + (ok ? "PATCHED" : "PENDING"));
            System.exit(ok ? 0 : 1);
        }
        System.out.println("APPLY_RESULT=OK");
    }

    private static boolean processTacz(Path jarPath, boolean checkOnly) throws Exception {
        byte[] bulletRaw;
        byte[] hitboxRaw;
        byte[] walkRaw;
        boolean hasCooldownTag;
        boolean hasMarker;
        boolean hasSignatures = false;

        try (ZipFile zf = new ZipFile(jarPath.toFile())) {
            bulletRaw = readEntry(zf, BULLET_CLASS);
            hitboxRaw = readEntry(zf, HITBOX_CLASS);
            walkRaw = readEntry(zf, WALK_CLASS);
            if (bulletRaw == null || hitboxRaw == null || walkRaw == null) {
                throw new IllegalStateException("Missing required TaCZ target class in " + jarPath);
            }
            byte[] tagBytes = readEntry(zf, BYPASSES_COOLDOWN_ENTRY);
            hasCooldownTag = tagBytes != null && Arrays.equals(tagBytes, BYPASSES_COOLDOWN_BYTES);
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

        ClassNode bulletCn = readClass(bulletRaw);
        ClassNode hitboxCn = readClass(hitboxRaw);
        ClassNode walkCn = readClass(walkRaw);

        boolean bulletPatched = isBulletPatched(bulletCn);
        boolean hitboxPatched = isHitboxPatched(hitboxCn);
        boolean walkPatched = isWalkPatched(walkCn);

        if (checkOnly) {
            System.out.println(
                    "TACZ: bullet=" + (bulletPatched ? "PATCHED" : "PENDING")
                    + " hitbox=" + (hitboxPatched ? "PATCHED" : "PENDING")
                    + " walk=" + (walkPatched ? "PATCHED" : "PENDING")
                    + " cooldownTag=" + (hasCooldownTag ? "OK" : "PENDING")
                    + " marker=" + (hasMarker ? "OK" : "PENDING")
                    + " sigs=" + (hasSignatures ? "PRESENT" : "NONE"));
            return bulletPatched && hitboxPatched && walkPatched && hasCooldownTag && hasMarker && !hasSignatures;
        }

        if (bulletPatched && hitboxPatched && walkPatched && hasCooldownTag && hasMarker && !hasSignatures) {
            System.out.println("TACZ: already patched (no-op)");
            return true;
        }

        Map<String, byte[]> replacements = new LinkedHashMap<>();
        if (!bulletPatched) {
            patchBullet(bulletCn);
            replacements.put(BULLET_CLASS, writeAndVerify(bulletCn));
        }
        if (!hitboxPatched) {
            patchHitbox(hitboxCn);
            replacements.put(HITBOX_CLASS, writeAndVerify(hitboxCn));
        }
        if (!walkPatched) {
            patchWalk(walkCn);
            replacements.put(WALK_CLASS, writeAndVerify(walkCn));
        }
        if (!hasCooldownTag) {
            replacements.put(BYPASSES_COOLDOWN_ENTRY, BYPASSES_COOLDOWN_BYTES);
        }
        if (!hasMarker) {
            replacements.put(MARKER_ENTRY, MARKER_BYTES);
        }

        rewriteJar(jarPath, replacements);
        System.out.println("TACZ: patched successfully (" + replacements.size() + " updated entries)");
        return true;
    }

    // -------------------------------------------------------------------------
    // 1. EntityKineticBullet: LivingEntity.damageCooldownTime reset + >0 guard
    // -------------------------------------------------------------------------

    private static boolean isBulletPatched(ClassNode cn) {
        if (findMethod(cn, RESET_HELPER, RESET_HELPER_DESC) == null) {
            return false;
        }
        MethodNode tacAttack = findMethod(
                cn,
                "tacAttackEntity",
                "(L" + MULTIPART_OWNER + ";FLorg/apache/commons/lang3/tuple/Pair;)V");
        MethodNode onHit = findMethod(
                cn,
                "onHitEntity",
                "(Lcom/tacz/guns/util/TacHitResult;Lnet/minecraft/world/phys/Vec3;Lnet/minecraft/world/phys/Vec3;)V");
        if (tacAttack == null || onHit == null) {
            return false;
        }
        boolean attackCallsHelper = countStaticCalls(tacAttack, BULLET_OWNER, RESET_HELPER, RESET_HELPER_DESC) == 2;
        boolean onHitCallsHelper = countStaticCalls(onHit, BULLET_OWNER, RESET_HELPER, RESET_HELPER_DESC) >= 1;
        boolean onHitStillRaw = countVirtualCalls(
                onHit, "net/minecraft/world/entity/Entity", "setInvulnerableTime", "(I)V") > 0;
        return attackCallsHelper && onHitCallsHelper && !onHitStillRaw;
    }

    private static void patchBullet(ClassNode cn) {
        if (findMethod(cn, RESET_HELPER, RESET_HELPER_DESC) == null) {
            cn.methods.add(buildResetInvulnerableHelper());
        }

        MethodNode tacAttack = findMethod(
                cn,
                "tacAttackEntity",
                "(L" + MULTIPART_OWNER + ";FLorg/apache/commons/lang3/tuple/Pair;)V");
        if (tacAttack == null) {
            throw new IllegalStateException("tacAttackEntity not found in EntityKineticBullet");
        }
        rewriteTacAttackEntity(tacAttack);

        MethodNode onHit = findMethod(
                cn,
                "onHitEntity",
                "(Lcom/tacz/guns/util/TacHitResult;Lnet/minecraft/world/phys/Vec3;Lnet/minecraft/world/phys/Vec3;)V");
        if (onHit == null) {
            throw new IllegalStateException("onHitEntity not found in EntityKineticBullet");
        }
        int replaced = 0;
        for (AbstractInsnNode insn = onHit.instructions.getFirst(); insn != null; ) {
            AbstractInsnNode next = insn.getNext();
            if (insn.getOpcode() == Opcodes.INVOKEVIRTUAL && insn instanceof MethodInsnNode m) {
                if (m.owner.equals("net/minecraft/world/entity/Entity")
                        && m.name.equals("setInvulnerableTime")
                        && m.desc.equals("(I)V")) {
                    onHit.instructions.set(
                            m,
                            new MethodInsnNode(
                                    Opcodes.INVOKESTATIC, BULLET_OWNER, RESET_HELPER, RESET_HELPER_DESC, false));
                    replaced++;
                }
            }
            insn = next;
        }
        if (replaced < 1) {
            throw new IllegalStateException("Expected Entity.setInvulnerableTime(I)V call in EntityKineticBullet.onHitEntity");
        }
    }

    private static MethodNode buildResetInvulnerableHelper() {
        MethodNode mn = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, RESET_HELPER, RESET_HELPER_DESC, null, null);
        InsnList code = mn.instructions;
        LabelNode done = new LabelNode();

        code.add(new VarInsnNode(Opcodes.ALOAD, 0));
        code.add(new JumpInsnNode(Opcodes.IFNULL, done));

        code.add(new VarInsnNode(Opcodes.ALOAD, 0));
        code.add(new VarInsnNode(Opcodes.ILOAD, 1));
        code.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/Entity", "setInvulnerableTime", "(I)V", false));

        code.add(new VarInsnNode(Opcodes.ALOAD, 0));
        code.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/world/entity/LivingEntity"));
        code.add(new JumpInsnNode(Opcodes.IFEQ, done));

        code.add(new VarInsnNode(Opcodes.ALOAD, 0));
        code.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/entity/LivingEntity"));
        code.add(new VarInsnNode(Opcodes.ILOAD, 1));
        code.add(new FieldInsnNode(
                Opcodes.PUTFIELD, "net/minecraft/world/entity/LivingEntity", "damageCooldownTime", "I"));

        code.add(done);
        code.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        code.add(new InsnNode(Opcodes.RETURN));

        mn.maxStack = 2;
        mn.maxLocals = 2;
        return mn;
    }

    private static void rewriteTacAttackEntity(MethodNode mn) {
        mn.instructions.clear();
        if (mn.tryCatchBlocks != null) {
            mn.tryCatchBlocks.clear();
        }
        if (mn.localVariables != null) {
            mn.localVariables.clear();
        }

        InsnList c = mn.instructions;
        LabelNode doNonAp = new LabelNode();
        LabelNode checkAp = new LabelNode();
        LabelNode done = new LabelNode();

        // DamageSource nonApSource = (DamageSource) sources.getLeft();
        c.add(new VarInsnNode(Opcodes.ALOAD, 3));
        c.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, "org/apache/commons/lang3/tuple/Pair", "getLeft", "()Ljava/lang/Object;", false));
        c.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/damagesource/DamageSource"));
        c.add(new VarInsnNode(Opcodes.ASTORE, 4));

        // DamageSource apSource = (DamageSource) sources.getRight();
        c.add(new VarInsnNode(Opcodes.ALOAD, 3));
        c.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, "org/apache/commons/lang3/tuple/Pair", "getRight", "()Ljava/lang/Object;", false));
        c.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/damagesource/DamageSource"));
        c.add(new VarInsnNode(Opcodes.ASTORE, 5));

        // float apRatio = Math.clamp(this.armorIgnore, 0.0f, 1.0f);
        c.add(new VarInsnNode(Opcodes.ALOAD, 0));
        c.add(new FieldInsnNode(Opcodes.GETFIELD, BULLET_OWNER, "armorIgnore", "F"));
        c.add(new InsnNode(Opcodes.FCONST_0));
        c.add(new InsnNode(Opcodes.FCONST_1));
        c.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "clamp", "(FFF)F", false));
        c.add(new VarInsnNode(Opcodes.FSTORE, 6));

        // float nonApRatio = 1.0f - apRatio;
        c.add(new InsnNode(Opcodes.FCONST_1));
        c.add(new VarInsnNode(Opcodes.FLOAD, 6));
        c.add(new InsnNode(Opcodes.FSUB));
        c.add(new VarInsnNode(Opcodes.FSTORE, 7));

        // float nonApDmg = damage * nonApRatio;
        c.add(new VarInsnNode(Opcodes.FLOAD, 2));
        c.add(new VarInsnNode(Opcodes.FLOAD, 7));
        c.add(new InsnNode(Opcodes.FMUL));
        c.add(new VarInsnNode(Opcodes.FSTORE, 8));

        // float apDmg = damage * apRatio;
        c.add(new VarInsnNode(Opcodes.FLOAD, 2));
        c.add(new VarInsnNode(Opcodes.FLOAD, 6));
        c.add(new InsnNode(Opcodes.FMUL));
        c.add(new VarInsnNode(Opcodes.FSTORE, 9));

        // if (nonApDmg > 0.0f || apDmg <= 0.0f) { reset + hurt(nonApSource, nonApDmg); }
        c.add(new VarInsnNode(Opcodes.FLOAD, 8));
        c.add(new InsnNode(Opcodes.FCONST_0));
        c.add(new InsnNode(Opcodes.FCMPL));
        c.add(new JumpInsnNode(Opcodes.IFGT, doNonAp));
        c.add(new VarInsnNode(Opcodes.FLOAD, 9));
        c.add(new InsnNode(Opcodes.FCONST_0));
        c.add(new InsnNode(Opcodes.FCMPL));
        c.add(new JumpInsnNode(Opcodes.IFGT, checkAp));

        Object[] fullLocals = new Object[] {
            BULLET_OWNER,
            MULTIPART_OWNER,
            Opcodes.FLOAT,
            "org/apache/commons/lang3/tuple/Pair",
            "net/minecraft/world/damagesource/DamageSource",
            "net/minecraft/world/damagesource/DamageSource",
            Opcodes.FLOAT,
            Opcodes.FLOAT,
            Opcodes.FLOAT,
            Opcodes.FLOAT
        };

        c.add(doNonAp);
        c.add(new FrameNode(Opcodes.F_FULL, fullLocals.length, fullLocals, 0, new Object[0]));
        c.add(new VarInsnNode(Opcodes.ALOAD, 1));
        c.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, MULTIPART_OWNER, "core", "()Lnet/minecraft/world/entity/Entity;", false));
        c.add(new InsnNode(Opcodes.ICONST_0));
        c.add(new MethodInsnNode(Opcodes.INVOKESTATIC, BULLET_OWNER, RESET_HELPER, RESET_HELPER_DESC, false));
        c.add(new VarInsnNode(Opcodes.ALOAD, 1));
        c.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, MULTIPART_OWNER, "hitPart", "()Lnet/minecraft/world/entity/Entity;", false));
        c.add(new VarInsnNode(Opcodes.ALOAD, 4));
        c.add(new VarInsnNode(Opcodes.FLOAD, 8));
        c.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL,
                "net/minecraft/world/entity/Entity",
                "hurt",
                "(Lnet/minecraft/world/damagesource/DamageSource;F)V",
                false));

        // if (apDmg > 0.0f) { reset + hurt(apSource, apDmg); }
        c.add(checkAp);
        c.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        c.add(new VarInsnNode(Opcodes.FLOAD, 9));
        c.add(new InsnNode(Opcodes.FCONST_0));
        c.add(new InsnNode(Opcodes.FCMPL));
        c.add(new JumpInsnNode(Opcodes.IFLE, done));
        c.add(new VarInsnNode(Opcodes.ALOAD, 1));
        c.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, MULTIPART_OWNER, "core", "()Lnet/minecraft/world/entity/Entity;", false));
        c.add(new InsnNode(Opcodes.ICONST_0));
        c.add(new MethodInsnNode(Opcodes.INVOKESTATIC, BULLET_OWNER, RESET_HELPER, RESET_HELPER_DESC, false));
        c.add(new VarInsnNode(Opcodes.ALOAD, 1));
        c.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, MULTIPART_OWNER, "hitPart", "()Lnet/minecraft/world/entity/Entity;", false));
        c.add(new VarInsnNode(Opcodes.ALOAD, 5));
        c.add(new VarInsnNode(Opcodes.FLOAD, 9));
        c.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL,
                "net/minecraft/world/entity/Entity",
                "hurt",
                "(Lnet/minecraft/world/damagesource/DamageSource;F)V",
                false));

        c.add(done);
        c.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        c.add(new InsnNode(Opcodes.RETURN));

        mn.maxStack = 4;
        mn.maxLocals = 10;
    }

    // -------------------------------------------------------------------------
    // 2. HitboxHelper: do not shift regular mob hitboxes -5.0 * velocity away
    // -------------------------------------------------------------------------

    private static boolean isHitboxPatched(ClassNode cn) {
        if (findMethod(cn, HITBOX_HELPER, HITBOX_HELPER_DESC) == null) {
            return false;
        }
        MethodNode mn = findMethod(
                cn,
                "getFixedBoundingBox",
                "(Lnet/minecraft/world/entity/Entity;Lnet/minecraft/world/entity/Entity;)Lnet/minecraft/world/phys/AABB;");
        return mn != null && countStaticCalls(mn, HITBOX_OWNER, HITBOX_HELPER, HITBOX_HELPER_DESC) == 1;
    }

    private static void patchHitbox(ClassNode cn) {
        if (findMethod(cn, HITBOX_HELPER, HITBOX_HELPER_DESC) == null) {
            cn.methods.add(buildHitboxOffsetHelper());
        }
        MethodNode mn = findMethod(
                cn,
                "getFixedBoundingBox",
                "(Lnet/minecraft/world/entity/Entity;Lnet/minecraft/world/entity/Entity;)Lnet/minecraft/world/phys/AABB;");
        if (mn == null) {
            throw new IllegalStateException("getFixedBoundingBox not found in HitboxHelper");
        }

        // Locate the trailing unconditional `boundingBox = boundingBox.move(velocity.multiply(-5.0, -5.0, -5.0))`
        // sequence immediately before `aload 2; areturn`.
        AbstractInsnNode targetStart = null;
        AbstractInsnNode targetEnd = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.ALOAD && ((VarInsnNode) n).var == 2) {
                AbstractInsnNode n1 = nextReal(n);
                AbstractInsnNode n2 = nextReal(n1);
                AbstractInsnNode n3 = nextReal(n2);
                AbstractInsnNode n4 = nextReal(n3);
                AbstractInsnNode n5 = nextReal(n4);
                AbstractInsnNode n6 = nextReal(n5);
                AbstractInsnNode n7 = nextReal(n6);
                if (n1 != null && n1.getOpcode() == Opcodes.ALOAD && ((VarInsnNode) n1).var == 3
                        && isDoubleLdc(n2, -5.0d)
                        && isDoubleLdc(n3, -5.0d)
                        && isDoubleLdc(n4, -5.0d)
                        && n5 instanceof MethodInsnNode m5
                        && m5.owner.equals("net/minecraft/world/phys/Vec3")
                        && m5.name.equals("multiply")
                        && m5.desc.equals("(DDD)Lnet/minecraft/world/phys/Vec3;")
                        && n6 instanceof MethodInsnNode m6
                        && m6.owner.equals("net/minecraft/world/phys/AABB")
                        && m6.name.equals("move")
                        && m6.desc.equals("(Lnet/minecraft/world/phys/Vec3;)Lnet/minecraft/world/phys/AABB;")
                        && n7 != null && n7.getOpcode() == Opcodes.ASTORE && ((VarInsnNode) n7).var == 2) {
                    targetStart = n;
                    targetEnd = n7;
                }
            }
        }
        if (targetStart == null || targetEnd == null) {
            throw new IllegalStateException("Could not locate -5.0 velocity.multiply block in HitboxHelper.getFixedBoundingBox");
        }

        InsnList repl = new InsnList();
        repl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        repl.add(new VarInsnNode(Opcodes.ALOAD, 2));
        repl.add(new VarInsnNode(Opcodes.ALOAD, 3));
        repl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HITBOX_OWNER, HITBOX_HELPER, HITBOX_HELPER_DESC, false));
        repl.add(new VarInsnNode(Opcodes.ASTORE, 2));

        mn.instructions.insertBefore(targetStart, repl);
        AbstractInsnNode cur = targetStart;
        while (true) {
            AbstractInsnNode nxt = cur.getNext();
            mn.instructions.remove(cur);
            if (cur == targetEnd) {
                break;
            }
            cur = nxt;
        }
    }

    private static MethodNode buildHitboxOffsetHelper() {
        MethodNode mn = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, HITBOX_HELPER, HITBOX_HELPER_DESC, null, null);
        InsnList c = mn.instructions;
        LabelNode legacyShift = new LabelNode();
        LabelNode mobExpand = new LabelNode();

        // if (entity instanceof ServerPlayer || entity.getVehicle() != null || entity instanceof ITargetEntity)
        c.add(new VarInsnNode(Opcodes.ALOAD, 0));
        c.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/server/level/ServerPlayer"));
        c.add(new JumpInsnNode(Opcodes.IFNE, legacyShift));

        c.add(new VarInsnNode(Opcodes.ALOAD, 0));
        c.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL,
                "net/minecraft/world/entity/Entity",
                "getVehicle",
                "()Lnet/minecraft/world/entity/Entity;",
                false));
        c.add(new JumpInsnNode(Opcodes.IFNONNULL, legacyShift));

        c.add(new VarInsnNode(Opcodes.ALOAD, 0));
        c.add(new TypeInsnNode(Opcodes.INSTANCEOF, "com/tacz/guns/api/entity/ITargetEntity"));
        c.add(new JumpInsnNode(Opcodes.IFEQ, mobExpand));

        c.add(legacyShift);
        c.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        c.add(new VarInsnNode(Opcodes.ALOAD, 1));
        c.add(new VarInsnNode(Opcodes.ALOAD, 2));
        c.add(new LdcInsnNode(-5.0d));
        c.add(new LdcInsnNode(-5.0d));
        c.add(new LdcInsnNode(-5.0d));
        c.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL,
                "net/minecraft/world/phys/Vec3",
                "multiply",
                "(DDD)Lnet/minecraft/world/phys/Vec3;",
                false));
        c.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL,
                "net/minecraft/world/phys/AABB",
                "move",
                "(Lnet/minecraft/world/phys/Vec3;)Lnet/minecraft/world/phys/AABB;",
                false));
        c.add(new InsnNode(Opcodes.ARETURN));

        // Regular mobs: keep current body AABB covered + sweep 1 tick backward horizontally
        c.add(mobExpand);
        c.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        c.add(new VarInsnNode(Opcodes.ALOAD, 1));
        c.add(new VarInsnNode(Opcodes.ALOAD, 2));
        c.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/world/phys/Vec3", "x", "D"));
        c.add(new InsnNode(Opcodes.DNEG));
        c.add(new InsnNode(Opcodes.DCONST_0));
        c.add(new VarInsnNode(Opcodes.ALOAD, 2));
        c.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/world/phys/Vec3", "z", "D"));
        c.add(new InsnNode(Opcodes.DNEG));
        c.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL,
                "net/minecraft/world/phys/AABB",
                "expandTowards",
                "(DDD)Lnet/minecraft/world/phys/AABB;",
                false));
        c.add(new InsnNode(Opcodes.ARETURN));

        mn.maxStack = 8;
        mn.maxLocals = 3;
        return mn;
    }

    // -------------------------------------------------------------------------
    // 3. GunAnimationStateContext: smooth ClientAvatarState interpolated walkDist
    // -------------------------------------------------------------------------

    private static boolean isWalkPatched(ClassNode cn) {
        if (findMethod(cn, WALK_HELPER, WALK_HELPER_DESC) == null) {
            return false;
        }
        MethodNode getWalk = findMethod(
                cn, "lambda$getWalkDist$0", "(Lnet/minecraft/world/entity/Entity;)Ljava/lang/Float;");
        MethodNode anchorWalk = findMethod(
                cn, "lambda$anchorWalkDist$0", "(Lnet/minecraft/world/entity/Entity;)Ljava/lang/Object;");
        return getWalk != null
                && anchorWalk != null
                && countSpecialOrVirtualCalls(getWalk, WALK_OWNER, WALK_HELPER, WALK_HELPER_DESC) == 1
                && countSpecialOrVirtualCalls(anchorWalk, WALK_OWNER, WALK_HELPER, WALK_HELPER_DESC) == 1;
    }

    private static void patchWalk(ClassNode cn) {
        if (findMethod(cn, WALK_HELPER, WALK_HELPER_DESC) == null) {
            cn.methods.add(buildReadWalkDistHelper());
        }
        MethodNode getWalk = findMethod(
                cn, "lambda$getWalkDist$0", "(Lnet/minecraft/world/entity/Entity;)Ljava/lang/Float;");
        MethodNode anchorWalk = findMethod(
                cn, "lambda$anchorWalkDist$0", "(Lnet/minecraft/world/entity/Entity;)Ljava/lang/Object;");
        if (getWalk == null || anchorWalk == null) {
            throw new IllegalStateException("WalkDist lambdas not found in GunAnimationStateContext");
        }

        // lambda$getWalkDist$0(Entity): return Float.valueOf(this.oalgo$readWalkDist(entity) - this.walkDistAnchor);
        getWalk.instructions.clear();
        if (getWalk.tryCatchBlocks != null) {
            getWalk.tryCatchBlocks.clear();
        }
        if (getWalk.localVariables != null) {
            getWalk.localVariables.clear();
        }
        getWalk.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        getWalk.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        getWalk.instructions.add(new MethodInsnNode(
                Opcodes.INVOKESPECIAL, WALK_OWNER, WALK_HELPER, WALK_HELPER_DESC, false));
        getWalk.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        getWalk.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, WALK_OWNER, "walkDistAnchor", "F"));
        getWalk.instructions.add(new InsnNode(Opcodes.FSUB));
        getWalk.instructions.add(new MethodInsnNode(
                Opcodes.INVOKESTATIC, "java/lang/Float", "valueOf", "(F)Ljava/lang/Float;", false));
        getWalk.instructions.add(new InsnNode(Opcodes.ARETURN));
        getWalk.maxStack = 3;
        getWalk.maxLocals = 2;

        // lambda$anchorWalkDist$0(Entity): this.walkDistAnchor = this.oalgo$readWalkDist(entity); return null;
        anchorWalk.instructions.clear();
        if (anchorWalk.tryCatchBlocks != null) {
            anchorWalk.tryCatchBlocks.clear();
        }
        if (anchorWalk.localVariables != null) {
            anchorWalk.localVariables.clear();
        }
        anchorWalk.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        anchorWalk.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        anchorWalk.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        anchorWalk.instructions.add(new MethodInsnNode(
                Opcodes.INVOKESPECIAL, WALK_OWNER, WALK_HELPER, WALK_HELPER_DESC, false));
        anchorWalk.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, WALK_OWNER, "walkDistAnchor", "F"));
        anchorWalk.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
        anchorWalk.instructions.add(new InsnNode(Opcodes.ARETURN));
        anchorWalk.maxStack = 3;
        anchorWalk.maxLocals = 2;
    }

    private static MethodNode buildReadWalkDistHelper() {
        MethodNode mn = new MethodNode(Opcodes.ACC_PRIVATE, WALK_HELPER, WALK_HELPER_DESC, null, null);
        InsnList c = mn.instructions;
        LabelNode fallback = new LabelNode();

        c.add(new VarInsnNode(Opcodes.ALOAD, 1));
        c.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/client/entity/ClientAvatarEntity"));
        c.add(new JumpInsnNode(Opcodes.IFEQ, fallback));

        c.add(new VarInsnNode(Opcodes.ALOAD, 1));
        c.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/client/entity/ClientAvatarEntity"));
        c.add(new MethodInsnNode(
                Opcodes.INVOKEINTERFACE,
                "net/minecraft/client/entity/ClientAvatarEntity",
                "avatarState",
                "()Lnet/minecraft/client/entity/ClientAvatarState;",
                true));
        c.add(new VarInsnNode(Opcodes.ALOAD, 0));
        c.add(new FieldInsnNode(Opcodes.GETFIELD, WALK_OWNER, "partialTicks", "F"));
        c.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL,
                "net/minecraft/client/entity/ClientAvatarState",
                "getInterpolatedWalkDistance",
                "(F)F",
                false));
        c.add(new InsnNode(Opcodes.FRETURN));

        c.add(fallback);
        c.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        c.add(new VarInsnNode(Opcodes.ALOAD, 1));
        c.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/world/entity/Entity", "moveDist", "F"));
        c.add(new InsnNode(Opcodes.FRETURN));

        mn.maxStack = 2;
        mn.maxLocals = 2;
        return mn;
    }

    // -------------------------------------------------------------------------
    // Shared ASM & ZIP utilities
    // -------------------------------------------------------------------------

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        if (n == null) {
            return null;
        }
        AbstractInsnNode cur = n.getNext();
        while (cur != null && (cur instanceof LabelNode || cur instanceof LineNumberNode || cur instanceof FrameNode)) {
            cur = cur.getNext();
        }
        return cur;
    }

    private static boolean isDoubleLdc(AbstractInsnNode n, double val) {
        return n instanceof LdcInsnNode ldc
                && ldc.cst instanceof Double d
                && Double.compare(d.doubleValue(), val) == 0;
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (m.name.equals(name) && m.desc.equals(desc)) {
                return m;
            }
        }
        return null;
    }

    private static int countStaticCalls(MethodNode mn, String owner, String name, String desc) {
        int count = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.INVOKESTATIC && n instanceof MethodInsnNode m
                    && m.owner.equals(owner) && m.name.equals(name) && m.desc.equals(desc)) {
                count++;
            }
        }
        return count;
    }

    private static int countVirtualCalls(MethodNode mn, String owner, String name, String desc) {
        int count = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.INVOKEVIRTUAL && n instanceof MethodInsnNode m
                    && m.owner.equals(owner) && m.name.equals(name) && m.desc.equals(desc)) {
                count++;
            }
        }
        return count;
    }

    private static int countSpecialOrVirtualCalls(MethodNode mn, String owner, String name, String desc) {
        int count = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if ((n.getOpcode() == Opcodes.INVOKESPECIAL || n.getOpcode() == Opcodes.INVOKEVIRTUAL)
                    && n instanceof MethodInsnNode m
                    && m.owner.equals(owner) && m.name.equals(name) && m.desc.equals(desc)) {
                count++;
            }
        }
        return count;
    }

    private static ClassNode readClass(byte[] raw) {
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, 0);
        return cn;
    }

    private static byte[] writeAndVerify(ClassNode cn) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        ClassReader verifyReader = new ClassReader(out);
        CheckClassAdapter checker = new CheckClassAdapter(new ClassWriter(0), true);
        verifyReader.accept(checker, 0);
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
        if (!name.startsWith("META-INF/")) {
            return false;
        }
        String upper = name.toUpperCase(Locale.ROOT);
        return upper.endsWith(".SF") || upper.endsWith(".RSA") || upper.endsWith(".DSA") || upper.endsWith(".EC");
    }

    private static void rewriteJar(Path jarPath, Map<String, byte[]> replacements) throws Exception {
        Path tmp = Files.createTempFile(jarPath.getParent(), jarPath.getFileName().toString() + ".", ".tmp");
        Set<String> written = new HashSet<>();
        byte[] buf = new byte[IO_BUF];
        try {
            try (ZipFile zf = new ZipFile(jarPath.toFile());
                 ZipOutputStream zos = new ZipOutputStream(new BufferedOutputStream(Files.newOutputStream(tmp), IO_BUF))) {
                Enumeration<? extends ZipEntry> en = zf.entries();
                while (en.hasMoreElements()) {
                    ZipEntry in = en.nextElement();
                    String name = in.getName();
                    if (isSignatureFile(name)) {
                        continue;
                    }
                    if (!written.add(name)) {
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
    for r in DEFAULT_ASM_ROOTS:
        p = Path(r)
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
        description="Apply or check MC 26.4 TaCZ bullet registration & sprint animation fix."
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--apply", action="store_true", help="Apply patch to mods directory.")
    mode.add_argument("--check", action="store_true", help="Check whether patch is applied.")
    parser.add_argument("mods_dir", type=Path, help="Directory containing tacz-neoforge-26.4-1.2.0-hotfix2.jar.")
    parser.add_argument("--asm-dir", type=Path, default=None, help="Optional directory containing OW2 ASM 9.x jars.")
    args = parser.parse_args(argv)

    mods_dir = args.mods_dir.resolve()
    if not (mods_dir / TACZ_JAR).is_file():
        print(f"ERROR: missing {mods_dir / TACZ_JAR}", file=sys.stderr)
        return 1

    try:
        java_exe = find_executable(DEFAULT_JAVA_CANDIDATES, "java")
        javac_exe = find_executable(DEFAULT_JAVAC_CANDIDATES, "javac")
        asm_jars = collect_asm_jars(args.asm_dir)
    except Exception as exc:
        print(f"TOOLING_ERROR: {exc}", file=sys.stderr)
        return 2

    cp = os.pathsep.join(asm_jars)
    with tempfile.TemporaryDirectory(prefix="oalgo_p3r_tacz_cs_") as td:
        td_path = Path(td)
        src = td_path / "SwarmP3rTaczCombatSprintPatcher.java"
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
            [java_exe, "-cp", run_cp, "SwarmP3rTaczCombatSprintPatcher", action, str(mods_dir)],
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
        verify_zip_python(mods_dir / TACZ_JAR)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
