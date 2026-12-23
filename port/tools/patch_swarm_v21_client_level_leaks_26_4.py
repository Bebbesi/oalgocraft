#!/usr/bin/env python3
"""Idempotent, deterministic OW2 ASM 9.x patcher for five client level leaks (MC 26.4).

Bug: every dimension change left the previous ClientLevel, its LocalPlayer and its chunks in memory until the game was
closed. A heap dump taken at the title screen after 11 dimension changes held 12 of each. Five mods kept them alive, each
on its own, so all five need the fix:

  --target ironsspells (IronsSpellbooks-Suite-26.4.jar) and --target alexscaves (AlexsCaves-Suite-26.4.jar)
     AzArmorRenderStateCache.ENTITY_BY_RENDER_STATE and CitadelRenderStateTracker.LIVING_ENTITIES are WeakHashMaps from
     render state to entity. The player leads back to its render state, so the strong value keeps its own weak key
     alive. Store the entity in a WeakReference.
  --target ntgl (ntgl-26.4-3.1.8.jar)
     PlayerEventHandler.lastSelectedSlots is a HashMap keyed by (hand, player) that is never cleared, and every
     dimension change makes a new LocalPlayer. Key it by (hand, player UUID).
  --target iv (Immersive-Vehicles-26.4-24.0.0.jar)
     - EntityManager.managers keeps every world wrapper: remove it in onUnload. The list becomes a CopyOnWriteArrayList,
       because the client and the server thread both change it.
     - WrapperWorld registers itself on the event bus and never leaves: unregister it when its level unloads.
     - WrapperPlayer.playerClientWrappers is cleared when a level unloads, but the old player is wrapped again before
       the new one exists. Drop the players of other client levels when a client player gets a new wrapper.
  --target vs2 (VS2-Suite-26.4.jar)
     MixinEntitySectionStorage.setLevel subscribes the entity storage of every client level to the global
     ShipLoadEventClient and never unsubscribes. Subscribe through a WeakReference; the listener unregisters itself at
     the first event after its level is gone.
     SeamlessChunksManager registers two packet handlers and a ship listener for every server connection and drops the
     handles, so the connection of a world that was left stays in memory, and in singleplayer the whole stopped server
     with it. Keep the handles and unregister them in cleanup(), which already runs when the connection closes.

Exit codes:
  0: patched (or already patched)
  1: unpatched (under --check) or runtime error
  2: bytecode precondition mismatch (refuses to mutate unexpected bytecode)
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

TARGETS = {
    "ironsspells": ("mod/azure/azurelib/render/armor/AzArmorRenderStateCache",),
    "alexscaves": ("com/github/alexthe666/citadel/client/event/CitadelRenderStateTracker",),
    "ntgl": ("com/nukateam/ntgl/common/handlers/PlayerEventHandler",),
    "iv": ("minecrafttransportsimulator/baseclasses/EntityManager", "mcinterface261/WrapperWorld",
           "mcinterface261/WrapperPlayer"),
    "vs2": ("org/valkyrienskies/mod/mixin/feature/shipyard_entities/MixinEntitySectionStorage",
            "org/valkyrienskies/mod/common/assembly/SeamlessChunksManager"),
}
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)

JAVA_PATCHER_SOURCE = r"""
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;

public final class PatchClientLevelLeaks implements Opcodes {
    private static final String AZURE = "mod/azure/azurelib/render/armor/AzArmorRenderStateCache";
    private static final String CITADEL = "com/github/alexthe666/citadel/client/event/CitadelRenderStateTracker";
    private static final String NTGL = "com/nukateam/ntgl/common/handlers/PlayerEventHandler";
    private static final String IV_MANAGER = "minecrafttransportsimulator/baseclasses/EntityManager";
    private static final String IV_WORLD = "mcinterface261/WrapperWorld";
    private static final String IV_PLAYER = "mcinterface261/WrapperPlayer";

    private static final String VS_STORAGE = "org/valkyrienskies/mod/mixin/feature/shipyard_entities/MixinEntitySectionStorage";
    private static final String VS_CHUNKS = "org/valkyrienskies/mod/common/assembly/SeamlessChunksManager";

    private static final String MAP = "java/util/Map";
    private static final String WEAK = "java/lang/ref/WeakReference";
    private static final String PAIR = "com/mojang/datafixers/util/Pair";
    private static final String PLAYER = "net/minecraft/world/entity/player/Player";
    private static final String LEVEL = "net/minecraft/world/level/Level";
    private static final String GET_LEVEL = "()L" + LEVEL + ";";
    private static final String BUS = "net/neoforged/bus/api/IEventBus";
    private static final String COW_LIST = "java/util/concurrent/CopyOnWriteArrayList";
    private static final String SHIP_EVENT = "org/valkyrienskies/core/impl/hooks/VSEvents$ShipLoadEventClient";
    private static final String SHIP_EVENTS = SHIP_EVENT + "$Companion";
    private static final String LISTENER = "org/valkyrienskies/core/api/event/RegisteredListener";
    private static final String CONSUMER = "org/valkyrienskies/core/api/event/EventConsumer";
    private static final String ON_SHIP_LOAD = "oalgo$onShipLoad";
    private static final String HANDLES = "oalgo$handles";
    private static final String HANDLES_DESC = "Ljava/util/ArrayList;";
    private static final String REMEMBER = "oalgo$remember";
    private static final String UNREGISTER = "oalgo$unregisterAll";
    private static final String DEREF = "oalgo$entityOf";
    private static final String DROP = "oalgo$dropOtherLevels";
    private static final String DROP_DESC = "(L" + MAP + ";L" + PLAYER + ";)V";

    private static final class Mismatch extends RuntimeException {
        Mismatch(String message) { super(message); }
    }

    private static MethodNode method(ClassNode node, String name) {
        List<MethodNode> found = node.methods.stream().filter(m -> m.name.equals(name)).toList();
        if (found.size() != 1) throw new Mismatch(found.size() + " methods " + node.name + "." + name);
        return found.get(0);
    }

    private static boolean has(ClassNode node, String name) {
        return node.methods.stream().anyMatch(m -> m.name.equals(name));
    }

    private static MethodInsnNode call(int opcode, String owner, String name, String desc) {
        return new MethodInsnNode(opcode, owner, name, desc, opcode == INVOKEINTERFACE);
    }

    private static List<MethodInsnNode> calls(MethodNode method, String owner, String name) {
        List<MethodInsnNode> found = new ArrayList<>();
        for (AbstractInsnNode n : method.instructions) {
            if (n instanceof MethodInsnNode m && m.owner.equals(owner) && m.name.equals(name)) found.add(m);
        }
        return found;
    }

    private static MethodInsnNode onlyCall(MethodNode method, String owner, String name) {
        List<MethodInsnNode> found = calls(method, owner, name);
        if (found.size() != 1) throw new Mismatch(found.size() + " calls to " + owner + "." + name + " in " + method.name);
        return found.get(0);
    }

    private static AbstractInsnNode onlyReturn(MethodNode method) {
        AbstractInsnNode found = null;
        for (AbstractInsnNode n : method.instructions) {
            if (n.getOpcode() != RETURN) continue;
            if (found != null) throw new Mismatch("several returns in " + method.name);
            found = n;
        }
        if (found == null) throw new Mismatch("no return in " + method.name);
        return found;
    }

    private static AbstractInsnNode previous(AbstractInsnNode n) {
        do n = n.getPrevious(); while (n != null && n.getOpcode() < 0);
        return n;
    }

    private static void requireLoad(AbstractInsnNode n, int var, String where) {
        if (!(n instanceof VarInsnNode v) || v.getOpcode() != ALOAD || v.var != var) throw new Mismatch("no load of " + var + " in " + where);
    }

    /** put(state, entity) stores new WeakReference(entity); get(state) reads through it. */
    private static boolean weakValues(ClassNode node, String put, String field) {
        if (has(node, DEREF)) return false;
        MethodInsnNode store = onlyCall(method(node, put), MAP, "put");
        AbstractInsnNode entity = previous(store);
        requireLoad(entity, 1, put);
        MethodInsnNode read = onlyCall(method(node, "get"), MAP, "get");
        MethodNode putMethod = method(node, put);
        InsnList before = new InsnList();
        before.add(new TypeInsnNode(NEW, WEAK));
        before.add(new InsnNode(DUP));
        putMethod.instructions.insertBefore(entity, before);
        putMethod.instructions.insert(entity, call(INVOKESPECIAL, WEAK, "<init>", "(Ljava/lang/Object;)V"));
        method(node, "get").instructions.insert(read, call(INVOKESTATIC, node.name, DEREF, "(Ljava/lang/Object;)Ljava/lang/Object;"));
        node.fields.stream().filter(f -> f.name.equals(field)).findFirst()
                .orElseThrow(() -> new Mismatch("no field " + field)).signature = null;

        MethodNode deref = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, DEREF, "(Ljava/lang/Object;)Ljava/lang/Object;", null, null);
        LabelNode present = new LabelNode();
        InsnList code = deref.instructions;
        code.add(new VarInsnNode(ALOAD, 0));
        code.add(new JumpInsnNode(IFNONNULL, present));
        code.add(new InsnNode(ACONST_NULL));
        code.add(new InsnNode(ARETURN));
        code.add(present);
        code.add(new FrameNode(F_SAME, 0, null, 0, null));
        code.add(new VarInsnNode(ALOAD, 0));
        code.add(new TypeInsnNode(CHECKCAST, WEAK));
        code.add(call(INVOKEVIRTUAL, WEAK, "get", "()Ljava/lang/Object;"));
        code.add(new InsnNode(ARETURN));
        node.methods.add(deref);
        return true;
    }

    /** new Pair(hand, player) becomes new Pair(hand, player.getUUID()). */
    private static boolean ntglKeyByUuid(ClassNode node) {
        MethodNode tryEquip = method(node, "tryEquip");
        MethodInsnNode pair = onlyCall(tryEquip, PAIR, "<init>");
        AbstractInsnNode second = previous(pair);
        if (second instanceof MethodInsnNode m && m.name.equals("getUUID")) return false;
        requireLoad(second, 0, "tryEquip");
        tryEquip.instructions.insert(second, call(INVOKEVIRTUAL, PLAYER, "getUUID", "()Ljava/util/UUID;"));
        node.fields.stream().filter(f -> f.name.equals("lastSelectedSlots")).findFirst()
                .orElseThrow(() -> new Mismatch("no field lastSelectedSlots")).signature = null;
        return true;
    }

    private static boolean ivManager(ClassNode node) {
        MethodNode unload = method(node, "onUnload");
        if (!calls(unload, "java/util/List", "remove").isEmpty()) return false;
        MethodNode clinit = method(node, "<clinit>");
        FieldInsnNode store = null;
        for (AbstractInsnNode n : clinit.instructions) {
            if (n instanceof FieldInsnNode f && f.getOpcode() == PUTSTATIC && f.name.equals("managers")) store = f;
        }
        AbstractInsnNode init = store == null ? null : previous(store);
        AbstractInsnNode create = init == null ? null : previous(previous(init));
        if (!(init instanceof MethodInsnNode m) || !m.owner.equals("java/util/ArrayList") || !m.desc.equals("()V")
                || !(create instanceof TypeInsnNode t) || t.getOpcode() != NEW) throw new Mismatch("managers is not a new ArrayList()");
        m.owner = COW_LIST;
        t.desc = COW_LIST;
        InsnList code = new InsnList();
        code.add(new FieldInsnNode(GETSTATIC, IV_MANAGER, "managers", "Ljava/util/List;"));
        code.add(new VarInsnNode(ALOAD, 0));
        code.add(call(INVOKEINTERFACE, "java/util/List", "remove", "(Ljava/lang/Object;)Z"));
        code.add(new InsnNode(POP));
        // Goes after the label that the server branch jumps to, so both sides run it.
        unload.instructions.insertBefore(onlyReturn(unload), code);
        return true;
    }

    private static boolean ivWorld(ClassNode node) {
        MethodNode unload = method(node, "onIVWorldUnload");
        if (!calls(unload, BUS, "unregister").isEmpty()) return false;
        AbstractInsnNode pop = onlyCall(unload, MAP, "remove").getNext();
        while (pop.getOpcode() < 0) pop = pop.getNext();
        if (pop.getOpcode() != POP) throw new Mismatch("worldWrappers.remove result is used");
        InsnList code = new InsnList();
        code.add(new FieldInsnNode(GETSTATIC, "net/neoforged/neoforge/common/NeoForge", "EVENT_BUS", "L" + BUS + ";"));
        code.add(new VarInsnNode(ALOAD, 0));
        code.add(call(INVOKEINTERFACE, BUS, "unregister", "(Ljava/lang/Object;)V"));
        unload.instructions.insert(pop, code);
        return true;
    }

    private static boolean ivPlayer(ClassNode node) {
        if (has(node, DROP)) return false;
        MethodNode wrap = method(node, "getWrapperFor");
        AbstractInsnNode wrapper = previous(onlyCall(wrap, MAP, "put"));
        AbstractInsnNode player = previous(wrapper);
        AbstractInsnNode map = previous(player);
        requireLoad(wrapper, 2, "getWrapperFor");
        requireLoad(player, 0, "getWrapperFor");
        requireLoad(map, 1, "getWrapperFor");
        InsnList before = new InsnList();
        before.add(new VarInsnNode(ALOAD, 1));
        before.add(new VarInsnNode(ALOAD, 0));
        before.add(call(INVOKESTATIC, IV_PLAYER, DROP, DROP_DESC));
        wrap.instructions.insertBefore(map, before);

        // Level level = player.level(); if (!level.isClientSide()) return;
        // for (Iterator it = map.keySet().iterator(); it.hasNext();) if (((Player) it.next()).level() != level) it.remove();
        MethodNode drop = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, DROP, DROP_DESC, null, null);
        LabelNode client = new LabelNode(), loop = new LabelNode(), end = new LabelNode();
        InsnList code = drop.instructions;
        code.add(new VarInsnNode(ALOAD, 1));
        code.add(call(INVOKEVIRTUAL, PLAYER, "level", GET_LEVEL));
        code.add(new VarInsnNode(ASTORE, 2));
        code.add(new VarInsnNode(ALOAD, 2));
        code.add(call(INVOKEVIRTUAL, LEVEL, "isClientSide", "()Z"));
        code.add(new JumpInsnNode(IFNE, client));
        code.add(new InsnNode(RETURN));
        code.add(client);
        code.add(new FrameNode(F_APPEND, 1, new Object[] {LEVEL}, 0, null));
        code.add(new VarInsnNode(ALOAD, 0));
        code.add(call(INVOKEINTERFACE, MAP, "keySet", "()Ljava/util/Set;"));
        code.add(call(INVOKEINTERFACE, "java/util/Set", "iterator", "()Ljava/util/Iterator;"));
        code.add(new VarInsnNode(ASTORE, 3));
        code.add(loop);
        code.add(new FrameNode(F_APPEND, 1, new Object[] {"java/util/Iterator"}, 0, null));
        code.add(new VarInsnNode(ALOAD, 3));
        code.add(call(INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z"));
        code.add(new JumpInsnNode(IFEQ, end));
        code.add(new VarInsnNode(ALOAD, 3));
        code.add(call(INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;"));
        code.add(new TypeInsnNode(CHECKCAST, PLAYER));
        code.add(call(INVOKEVIRTUAL, PLAYER, "level", GET_LEVEL));
        code.add(new VarInsnNode(ALOAD, 2));
        code.add(new JumpInsnNode(IF_ACMPEQ, loop));
        code.add(new VarInsnNode(ALOAD, 3));
        code.add(call(INVOKEINTERFACE, "java/util/Iterator", "remove", "()V"));
        code.add(new JumpInsnNode(GOTO, loop));
        code.add(end);
        code.add(new FrameNode(F_SAME, 0, null, 0, null));
        code.add(new InsnNode(RETURN));
        node.methods.add(drop);
        return true;
    }

    /** on(this::handleShipLoad) becomes on((event, listener) -> onShipLoad(new WeakReference(this), event, listener)). */
    private static boolean vsStorage(ClassNode node) {
        if (has(node, ON_SHIP_LOAD)) return false;
        MethodNode setLevel = method(node, "setLevel");
        MethodInsnNode on = onlyCall(setLevel, SHIP_EVENTS, "on");
        if (!on.desc.startsWith("(Ljava/util/function/Consumer;)")
                || !(previous(on) instanceof InvokeDynamicInsnNode lambda) || lambda.bsmArgs.length != 3
                || !((Handle) lambda.bsmArgs[1]).getName().equals("handleShipLoad")) throw new Mismatch("setLevel does not subscribe handleShipLoad");
        AbstractInsnNode self = previous(lambda);
        requireLoad(self, 0, "setLevel");
        String implDesc = "(L" + WEAK + ";L" + SHIP_EVENT + ";L" + LISTENER + ";)V";
        InsnList before = new InsnList();
        before.add(new TypeInsnNode(NEW, WEAK));
        before.add(new InsnNode(DUP));
        setLevel.instructions.insertBefore(self, before);
        setLevel.instructions.insert(self, call(INVOKESPECIAL, WEAK, "<init>", "(Ljava/lang/Object;)V"));
        setLevel.instructions.set(lambda, new InvokeDynamicInsnNode("accept", "(L" + WEAK + ";)L" + CONSUMER + ";", lambda.bsm,
                Type.getMethodType("(Ljava/lang/Object;L" + LISTENER + ";)V"),
                new Handle(H_INVOKESTATIC, node.name, ON_SHIP_LOAD, implDesc, false),
                Type.getMethodType("(L" + SHIP_EVENT + ";L" + LISTENER + ";)V")));
        on.desc = "(L" + CONSUMER + ";)L" + LISTENER + ";";

        MethodNode handler = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, ON_SHIP_LOAD, implDesc, null, null);
        LabelNode alive = new LabelNode();
        InsnList code = handler.instructions;
        code.add(new VarInsnNode(ALOAD, 0));
        code.add(call(INVOKEVIRTUAL, WEAK, "get", "()Ljava/lang/Object;"));
        code.add(new TypeInsnNode(CHECKCAST, node.name));
        code.add(new VarInsnNode(ASTORE, 3));
        code.add(new VarInsnNode(ALOAD, 3));
        code.add(new JumpInsnNode(IFNONNULL, alive));
        code.add(new VarInsnNode(ALOAD, 2));
        code.add(call(INVOKEINTERFACE, LISTENER, "unregister", "()V"));
        code.add(new InsnNode(RETURN));
        code.add(alive);
        code.add(new FrameNode(F_APPEND, 1, new Object[] {node.name}, 0, null));
        code.add(new VarInsnNode(ALOAD, 3));
        code.add(new VarInsnNode(ALOAD, 1));
        code.add(call(INVOKEVIRTUAL, node.name, "handleShipLoad", "(L" + SHIP_EVENT + ";)V"));
        code.add(new InsnNode(RETURN));
        node.methods.add(handler);
        return true;
    }

    /** The constructor keeps the handles of its three registrations and cleanup() unregisters them. */
    private static boolean vsChunks(ClassNode node) {
        if (has(node, REMEMBER)) return false;
        MethodNode init = method(node, "<init>");
        List<MethodInsnNode> registrations = new ArrayList<>();
        for (AbstractInsnNode n : init.instructions) {
            if (n instanceof MethodInsnNode m && m.desc.endsWith(")L" + LISTENER + ";")) registrations.add(m);
        }
        if (registrations.size() != 3) throw new Mismatch(registrations.size() + " registrations in SeamlessChunksManager");
        String rememberDesc = "(L" + LISTENER + ";L" + node.name + ";)V";
        for (MethodInsnNode registration : registrations) {
            AbstractInsnNode pop = registration.getNext();
            while (pop != null && (pop.getOpcode() < 0 || pop.getOpcode() == NOP)) pop = pop.getNext();
            if (pop == null || pop.getOpcode() != POP) throw new Mismatch("a registration handle is used");
            init.instructions.insertBefore(pop, new VarInsnNode(ALOAD, 0));
            init.instructions.set(pop, call(INVOKESTATIC, node.name, REMEMBER, rememberDesc));
        }
        MethodNode cleanup = method(node, "cleanup");
        InsnList before = new InsnList();
        before.add(new VarInsnNode(ALOAD, 0));
        before.add(call(INVOKESTATIC, node.name, UNREGISTER, "(L" + node.name + ";)V"));
        cleanup.instructions.insert(before);
        node.fields.add(new FieldNode(ACC_PRIVATE | ACC_FINAL | ACC_SYNTHETIC, HANDLES, HANDLES_DESC, null, null));

        // this.handles = new ArrayList(), right after super()
        MethodInsnNode superInit = onlyCall(init, "java/lang/Object", "<init>");
        InsnList create = new InsnList();
        create.add(new VarInsnNode(ALOAD, 0));
        create.add(new TypeInsnNode(NEW, "java/util/ArrayList"));
        create.add(new InsnNode(DUP));
        create.add(call(INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V"));
        create.add(new FieldInsnNode(PUTFIELD, node.name, HANDLES, HANDLES_DESC));
        init.instructions.insert(superInit, create);

        MethodNode remember = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, REMEMBER, rememberDesc, null, null);
        remember.instructions.add(new VarInsnNode(ALOAD, 1));
        remember.instructions.add(new FieldInsnNode(GETFIELD, node.name, HANDLES, HANDLES_DESC));
        remember.instructions.add(new VarInsnNode(ALOAD, 0));
        remember.instructions.add(call(INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z"));
        remember.instructions.add(new InsnNode(POP));
        remember.instructions.add(new InsnNode(RETURN));
        node.methods.add(remember);

        // while (!handles.isEmpty()) ((RegisteredListener) handles.removeLast()).unregister();
        MethodNode unregister = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, UNREGISTER, "(L" + node.name + ";)V", null, null);
        LabelNode loop = new LabelNode(), end = new LabelNode();
        InsnList code = unregister.instructions;
        code.add(loop);
        code.add(new FrameNode(F_SAME, 0, null, 0, null));
        code.add(new VarInsnNode(ALOAD, 0));
        code.add(new FieldInsnNode(GETFIELD, node.name, HANDLES, HANDLES_DESC));
        code.add(call(INVOKEVIRTUAL, "java/util/ArrayList", "isEmpty", "()Z"));
        code.add(new JumpInsnNode(IFNE, end));
        code.add(new VarInsnNode(ALOAD, 0));
        code.add(new FieldInsnNode(GETFIELD, node.name, HANDLES, HANDLES_DESC));
        code.add(call(INVOKEVIRTUAL, "java/util/ArrayList", "removeLast", "()Ljava/lang/Object;"));
        code.add(new TypeInsnNode(CHECKCAST, LISTENER));
        code.add(call(INVOKEINTERFACE, LISTENER, "unregister", "()V"));
        code.add(new JumpInsnNode(GOTO, loop));
        code.add(end);
        code.add(new FrameNode(F_SAME, 0, null, 0, null));
        code.add(new InsnNode(RETURN));
        node.methods.add(unregister);
        return true;
    }

    private static boolean patch(ClassNode node) {
        return switch (node.name) {
            case AZURE -> weakValues(node, "capture", "ENTITY_BY_RENDER_STATE");
            case CITADEL -> weakValues(node, "put", "LIVING_ENTITIES");
            case NTGL -> ntglKeyByUuid(node);
            case IV_MANAGER -> ivManager(node);
            case IV_WORLD -> ivWorld(node);
            case IV_PLAYER -> ivPlayer(node);
            case VS_STORAGE -> vsStorage(node);
            case VS_CHUNKS -> vsChunks(node);
            default -> throw new Mismatch("unexpected class");
        };
    }

    /** args: check|patch, then pairs of input and output class files. */
    public static void main(String[] args) throws Exception {
        boolean unpatched = false;
        for (int i = 1; i < args.length; i += 2) {
            ClassReader reader = new ClassReader(Files.readAllBytes(Path.of(args[i])));
            ClassNode node = new ClassNode();
            reader.accept(node, 0);
            boolean changed;
            try {
                changed = patch(node);
            } catch (Mismatch e) {
                System.err.println("MISMATCH " + node.name + ": " + e.getMessage());
                System.exit(2);
                return;
            }
            boolean checkOnly = args[0].equals("check");
            System.out.println((!changed ? "ALREADY_PATCHED " : checkOnly ? "UNPATCHED " : "PATCHED ") + node.name);
            unpatched |= changed && checkOnly;
            if (!changed || checkOnly) continue;
            ClassWriter writer = new ClassWriter(reader, ClassWriter.COMPUTE_MAXS);
            node.accept(writer);
            Files.write(Path.of(args[i + 1]), writer.toByteArray());
        }
        System.exit(unpatched ? 1 : 0);
    }
}
"""


def find_java_bin(tool: str) -> str:
    java_home = os.environ.get("JAVA_HOME")
    if java_home:
        candidate = Path(java_home) / "bin" / (f"{tool}.exe" if os.name == "nt" else tool)
        if candidate.is_file():
            return str(candidate)
    found = shutil.which(tool)
    if not found:
        raise RuntimeError(f"Could not locate {tool} (set JAVA_HOME to a JDK 21 or newer)")
    return found


def find_asm_jars(explicit_dir: str | None) -> list[Path]:
    gradle_home = Path(os.environ.get("GRADLE_USER_HOME", str(Path.home() / ".gradle")))
    roots = [Path(d) for d in (explicit_dir, os.environ.get("ASM_LIB_DIR")) if d]
    roots.append(gradle_home / "caches" / "modules-2" / "files-2.1" / "org.ow2.asm")
    roots.append(Path.home() / ".m2" / "repository" / "org" / "ow2" / "asm")
    for root in roots:
        # Both jars from one root and one version: mixing ASM versions fails at runtime.
        for core in sorted(root.rglob("asm-9.*.jar"), reverse=True):
            tree = next(iter(root.rglob(core.name.replace("asm-", "asm-tree-", 1))), None)
            if tree:
                return [core, tree]
    raise RuntimeError("Could not locate asm-9.*.jar with its asm-tree jar; set --asm-dir or ASM_LIB_DIR")


def rewrite_jar(jar_path: Path, replacements: dict[str, bytes]) -> None:
    """Replace the given entries and keep every other entry's data, order, date and compression."""
    fd, tmp_name = tempfile.mkstemp(prefix=jar_path.name + ".", suffix=".tmp", dir=jar_path.parent)
    os.close(fd)
    tmp_path = Path(tmp_name)
    try:
        with zipfile.ZipFile(jar_path) as zin, zipfile.ZipFile(tmp_path, "w") as zout:
            for info in zin.infolist():
                data = replacements.get(info.filename)
                out = zipfile.ZipInfo(info.filename, info.date_time if data is None else FIXED_ZIP_TIME)
                out.compress_type = info.compress_type
                out.external_attr = info.external_attr
                out.create_system = info.create_system
                zout.writestr(out, zin.read(info) if data is None else data)
        with zipfile.ZipFile(tmp_path) as check:
            bad = check.testzip()
            if bad is not None:
                raise RuntimeError(f"Corrupt ZIP entry after rewrite: {bad}")
        os.replace(tmp_path, jar_path)
    finally:
        tmp_path.unlink(missing_ok=True)


def run(target: str, jar_path: Path, check_only: bool, asm_dir: str | None) -> int:
    entries = [f"{name}.class" for name in TARGETS[target]]
    try:
        with zipfile.ZipFile(jar_path) as jar:
            originals = [jar.read(entry) for entry in entries]
    except KeyError as error:
        print(f"ERROR: {jar_path}: {error}", file=sys.stderr)
        return 2
    javac, java = find_java_bin("javac"), find_java_bin("java")
    asm = os.pathsep.join(str(p) for p in find_asm_jars(asm_dir))
    with tempfile.TemporaryDirectory(prefix="patch_level_leaks_") as tmp_name:
        tmp = Path(tmp_name)
        source = tmp / "PatchClientLevelLeaks.java"
        source.write_text(JAVA_PATCHER_SOURCE, encoding="utf-8", newline="\n")
        if subprocess.run([javac, "-cp", asm, "-d", str(tmp), str(source)]).returncode != 0:
            return 1
        files = []
        for i, original in enumerate(originals):
            before = tmp / f"before{i}.class"
            before.write_bytes(original)
            files += [before, tmp / f"after{i}.class"]
        code = subprocess.run([java, "-cp", os.pathsep.join((asm, str(tmp))), "PatchClientLevelLeaks",
                               "check" if check_only else "patch", *map(str, files)]).returncode
        replacements = {entry: after.read_bytes() for entry, after in zip(entries, files[1::2]) if after.is_file()}
        if code == 0 and replacements:
            rewrite_jar(jar_path, replacements)
        return code


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Stop five mods from keeping every old client level in memory.")
    parser.add_argument("--target", required=True, choices=sorted(TARGETS), help="Which jar --jar is")
    parser.add_argument("--jar", required=True, type=Path, help="Path to the mod jar")
    parser.add_argument("--check", action="store_true", help="Only report: 0=patched, 1=unpatched, 2=mismatch")
    parser.add_argument("--asm-dir", help="Directory with the OW2 ASM 9.x jars (asm and asm-tree)")
    args = parser.parse_args(argv)
    if not args.jar.is_file():
        print(f"ERROR: JAR not found: {args.jar}", file=sys.stderr)
        return 1
    return run(args.target, args.jar, args.check, args.asm_dir)


if __name__ == "__main__":
    raise SystemExit(main())
