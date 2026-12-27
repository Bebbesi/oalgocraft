package dev.shadowsoffire.fastbench.util;

import org.junit.jupiter.api.Test;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassVisitor;
import org.objectweb.asm.MethodVisitor;
import org.objectweb.asm.Opcodes;

import java.io.InputStream;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicInteger;

import static org.junit.jupiter.api.Assertions.*;

class FastBenchBugFixTest {

    private static byte[] loadClassBytes(String internalName) throws Exception {
        try (InputStream in = FastBenchBugFixTest.class.getClassLoader().getResourceAsStream(internalName + ".class")) {
            assertNotNull(in, internalName + ".class must be readable from classpath");
            return in.readAllBytes();
        }
    }

    @Test
    void slotUpdateManagerDrainsBeforeRunIsolatesErrorsAndAllowsRequeue() {
        CraftingInventoryExt inv1 = new CraftingInventoryExt(null, 2, 2);
        CraftingInventoryExt inv2 = new CraftingInventoryExt(null, 2, 2);
        CraftingInventoryExt inv3 = new CraftingInventoryExt(null, 2, 2);
        AtomicInteger ran = new AtomicInteger();
        AtomicBoolean requeuedRan = new AtomicBoolean();

        SlotUpdateManager.enqueueRaw(inv1, () -> {
            ran.incrementAndGet();
            SlotUpdateManager.enqueueRaw(inv3, () -> requeuedRan.set(true));
            throw new RuntimeException("simulated broken recipe");
        });
        SlotUpdateManager.enqueueRaw(inv2, ran::incrementAndGet);

        // Must not throw, must still run inv2, and must defer requeued inv3 to the next flush.
        assertDoesNotThrow(SlotUpdateManager::flushPending);
        assertEquals(2, ran.get());
        assertFalse(requeuedRan.get());

        // Next flush runs the requeued task, not the poisoned inv1 task.
        SlotUpdateManager.flushPending();
        assertEquals(2, ran.get());
        assertTrue(requeuedRan.get());
    }

    @Test
    void mixinBackpackMenuGuardsSlotBoundsAndContinuesMergingOverflow() throws Exception {
        byte[] bytes = loadClassBytes("dev/shadowsoffire/fastbench/mixin/MixinBackpackMenu");
        List<String> calls = new ArrayList<>();
        new ClassReader(bytes).accept(new ClassVisitor(Opcodes.ASM9) {
            @Override
            public MethodVisitor visitMethod(int access, String name, String descriptor, String signature, String[] exceptions) {
                return new MethodVisitor(Opcodes.ASM9) {
                    @Override
                    public void visitMethodInsn(int opcode, String owner, String mName, String mDesc, boolean isInterface) {
                        calls.add(owner + "." + mName);
                    }
                };
            }
        }, 0);
        assertTrue(calls.stream().anyMatch(c -> c.endsWith(".size")),
                "MixinBackpackMenu must check container.slots.size() before merging into backpack slots 46..73");
        assertTrue(calls.stream().anyMatch(c -> c.endsWith("ItemStack.isEmpty")),
                "MixinBackpackMenu must check stack.isEmpty() to continue merging partial overflow");
    }

    @Test
    void mixinCraftingMenuGuardsCraftSlotsTypeAndIdentity() throws Exception {
        byte[] bytes = loadClassBytes("dev/shadowsoffire/fastbench/mixin/MixinCraftingMenu");
        List<String> instanceOfTypes = new ArrayList<>();
        new ClassReader(bytes).accept(new ClassVisitor(Opcodes.ASM9) {
            @Override
            public MethodVisitor visitMethod(int access, String name, String descriptor, String signature, String[] exceptions) {
                if ("fastbench_rewriteSlotChanges".equals(name)) {
                    return new MethodVisitor(Opcodes.ASM9) {
                        @Override
                        public void visitTypeInsn(int opcode, String type) {
                            if (opcode == Opcodes.INSTANCEOF) {
                                instanceOfTypes.add(type);
                            }
                        }
                    };
                }
                return null;
            }
        }, 0);
        assertTrue(instanceOfTypes.contains("net/minecraft/world/inventory/AbstractCraftingMenu"),
                "MixinCraftingMenu must check instanceof AbstractCraftingMenu");
        assertTrue(instanceOfTypes.contains("dev/shadowsoffire/fastbench/util/CraftingInventoryExt"),
                "MixinCraftingMenu must check instanceof CraftingInventoryExt before casting");
    }

    @Test
    void craftResultSlotExtRestoresCraftingPlayerInFinally() throws Exception {
        byte[] bytes = loadClassBytes("dev/shadowsoffire/fastbench/util/CraftResultSlotExt");
        List<String> calls = new ArrayList<>();
        AtomicInteger tryCatchCount = new AtomicInteger();
        new ClassReader(bytes).accept(new ClassVisitor(Opcodes.ASM9) {
            @Override
            public MethodVisitor visitMethod(int access, String name, String descriptor, String signature, String[] exceptions) {
                if ("onTake".equals(name)) {
                    return new MethodVisitor(Opcodes.ASM9) {
                        @Override
                        public void visitMethodInsn(int opcode, String owner, String mName, String mDesc, boolean isInterface) {
                            calls.add(owner + "." + mName);
                        }

                        @Override
                        public void visitTryCatchBlock(org.objectweb.asm.Label start, org.objectweb.asm.Label end, org.objectweb.asm.Label handler, String type) {
                            if (type == null) { // finally block
                                tryCatchCount.incrementAndGet();
                            }
                        }
                    };
                }
                return null;
            }
        }, 0);
        assertTrue(calls.stream().anyMatch(c -> c.endsWith("CommonHooks.getCraftingPlayer")),
                "CraftResultSlotExt.onTake must save prior crafting player");
        assertTrue(tryCatchCount.get() >= 1,
                "CraftResultSlotExt.onTake must restore crafting player in a finally block");
    }

    @Test
    void fastBenchUtilHandleShiftCraftChecksCodeInvariants() throws Exception {
        byte[] bytes = loadClassBytes("dev/shadowsoffire/fastbench/util/FastBenchUtil");
        List<String> shiftCalls = new ArrayList<>();
        List<String> slotChangedCalls = new ArrayList<>();
        AtomicInteger shiftFinallyCount = new AtomicInteger();
        new ClassReader(bytes).accept(new ClassVisitor(Opcodes.ASM9) {
            @Override
            public MethodVisitor visitMethod(int access, String name, String descriptor, String signature, String[] exceptions) {
                if ("handleShiftCraft".equals(name) && descriptor.contains("OutputMover")) {
                    return new MethodVisitor(Opcodes.ASM9) {
                        @Override
                        public void visitMethodInsn(int opcode, String owner, String mName, String mDesc, boolean isInterface) {
                            shiftCalls.add(owner + "." + mName);
                        }

                        @Override
                        public void visitTryCatchBlock(org.objectweb.asm.Label start, org.objectweb.asm.Label end, org.objectweb.asm.Label handler, String type) {
                            if (type == null) {
                                shiftFinallyCount.incrementAndGet();
                            }
                        }
                    };
                }
                if ("slotChangedCraftingGrid".equals(name)) {
                    return new MethodVisitor(Opcodes.ASM9) {
                        @Override
                        public void visitMethodInsn(int opcode, String owner, String mName, String mDesc, boolean isInterface) {
                            slotChangedCalls.add(owner + "." + mName);
                        }
                    };
                }
                return null;
            }
        }, 0);
        assertTrue(shiftFinallyCount.get() >= 1, "handleShiftCraft must reset craftMatrix.checkChanges in finally");
        assertTrue(shiftCalls.stream().anyMatch(c -> c.endsWith("Player.drop")),
                "handleShiftCraft must drop leftover output on partial merge");
        assertTrue(shiftCalls.stream().anyMatch(c -> c.endsWith("ItemStack.isItemEnabled")),
                "handleShiftCraft must check feature flag enablement");
        assertFalse(shiftCalls.stream().anyMatch(c -> c.endsWith("EventHooks.firePlayerCraftingEvent")),
                "handleShiftCraft must not double-fire PlayerCraftingEvent before mover.merge");
        assertTrue(shiftCalls.stream().anyMatch(c -> c.endsWith(".asCraftInput")),
                "handleShiftCraft must refresh CraftingInput inside the shift-craft loop");
        assertTrue(slotChangedCalls.stream().anyMatch(c -> c.endsWith("ResultContainer.setRecipeUsed")),
                "slotChangedCraftingGrid must enforce GameRules.LIMITED_CRAFTING via setRecipeUsed(ServerPlayer, RecipeHolder)");
        assertTrue(slotChangedCalls.stream().anyMatch(c -> c.endsWith("ItemStack.isItemEnabled")),
                "slotChangedCraftingGrid must check ItemStack.isItemEnabled");
    }
}
