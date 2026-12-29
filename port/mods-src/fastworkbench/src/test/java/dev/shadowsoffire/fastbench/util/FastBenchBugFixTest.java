package dev.shadowsoffire.fastbench.util;

import dev.shadowsoffire.fastbench.api.ICraftingContainer;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.inventory.AbstractContainerMenu;
import net.minecraft.world.inventory.ResultContainer;
import net.minecraft.world.item.ItemStack;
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

    @Test
    void craftResultSlotExtClampsRemainderMergeToMaxStackSize() throws Exception {
        assertEquals(0, CraftResultSlotExt.computeRemainderGridMergeCount(16, 1, 16),
                "Full 16-stack bucket must not over-stack to 17");
        assertEquals(1, CraftResultSlotExt.computeRemainderGridMergeCount(15, 2, 16),
                "Partial space must merge only the fitting portion");
        assertEquals(2, CraftResultSlotExt.computeRemainderGridMergeCount(14, 2, 16));
        assertEquals(0, CraftResultSlotExt.computeRemainderGridMergeCount(1, 1, 1),
                "Unstackable remainder must never stack in grid");
        assertEquals(4, CraftResultSlotExt.computeRemainderGridMergeCount(10, 4, 64));

        byte[] bytes = loadClassBytes("dev/shadowsoffire/fastbench/util/CraftResultSlotExt");
        List<String> calls = new ArrayList<>();
        new ClassReader(bytes).accept(new ClassVisitor(Opcodes.ASM9) {
            @Override
            public MethodVisitor visitMethod(int access, String name, String descriptor, String signature, String[] exceptions) {
                if ("onTake".equals(name)) {
                    return new MethodVisitor(Opcodes.ASM9) {
                        @Override
                        public void visitMethodInsn(int opcode, String owner, String mName, String mDesc, boolean isInterface) {
                            calls.add(owner + "." + mName);
                        }
                    };
                }
                return null;
            }
        }, 0);
        assertTrue(calls.stream().anyMatch(c -> c.endsWith(".computeRemainderGridMergeCount")),
                "CraftResultSlotExt.onTake must clamp remainder merging via computeRemainderGridMergeCount");
    }

    @Test
    void shiftCraftGuardsZeroProgressAndAlwaysRunsSlotChangedOnFullInventory() throws Exception {
        assertFalse(FastBenchUtil.shouldContinueShiftCraft(12345, 12345, 1),
                "Identical grid fingerprint after onTake must terminate loop to avoid infinite loops");
        assertTrue(FastBenchUtil.shouldContinueShiftCraft(12345, 54321, 1));
        assertFalse(FastBenchUtil.shouldContinueShiftCraft(1, 2, FastBenchUtil.MAX_SHIFT_CRAFT_ITERATIONS),
                "Hard iteration cap must prevent runaway loops");

        byte[] bytes = loadClassBytes("dev/shadowsoffire/fastbench/util/FastBenchUtil");
        AtomicInteger areturnCount = new AtomicInteger();
        List<String> shiftCalls = new ArrayList<>();
        new ClassReader(bytes).accept(new ClassVisitor(Opcodes.ASM9) {
            @Override
            public MethodVisitor visitMethod(int access, String name, String descriptor, String signature, String[] exceptions) {
                if ("handleShiftCraft".equals(name) && descriptor.contains("OutputMover")) {
                    return new MethodVisitor(Opcodes.ASM9) {
                        @Override
                        public void visitInsn(int opcode) {
                            if (opcode == Opcodes.ARETURN) {
                                areturnCount.incrementAndGet();
                            }
                        }

                        @Override
                        public void visitMethodInsn(int opcode, String owner, String mName, String mDesc, boolean isInterface) {
                            shiftCalls.add(mName);
                        }
                    };
                }
                return null;
            }
        }, 0);
        assertEquals(1, areturnCount.get(),
                "handleShiftCraft must have a single exit path after slotChangedCraftingGrid so full-inventory breaks resync");
        assertTrue(shiftCalls.contains("gridStateFingerprint"));
        assertTrue(shiftCalls.contains("shouldContinueShiftCraft"));
        assertTrue(shiftCalls.contains("slotChangedCraftingGrid"));
    }

    @Test
    void slotUpdateManagerRejectsNonCraftingMenusAndMismatchedResultContainers() {
        ResultContainer expected = new ResultContainer();
        ResultContainer other = new ResultContainer();

        AbstractContainerMenu chestLikeMenu = new AbstractContainerMenu(null, 1) {
            @Override
            public ItemStack quickMoveStack(Player player, int index) {
                return ItemStack.EMPTY;
            }

            @Override
            public boolean stillValid(Player player) {
                return true;
            }
        };

        class TestCraftingMenu extends AbstractContainerMenu implements ICraftingContainer {
            private final ResultContainer result;

            TestCraftingMenu(ResultContainer result) {
                super(null, 2);
                this.result = result;
            }

            @Override
            public ItemStack quickMoveStack(Player player, int index) {
                return ItemStack.EMPTY;
            }

            @Override
            public boolean stillValid(Player player) {
                return true;
            }

            @Override
            public ResultContainer getResult() {
                return result;
            }
        }

        assertFalse(SlotUpdateManager.isSameCraftingContainer(null, expected));
        assertFalse(SlotUpdateManager.isSameCraftingContainer(chestLikeMenu, expected),
                "Switching to a non-crafting container (e.g. Chest) must skip stale queued crafting update");
        assertFalse(SlotUpdateManager.isSameCraftingContainer(new TestCraftingMenu(other), expected));
        assertTrue(SlotUpdateManager.isSameCraftingContainer(new TestCraftingMenu(expected), expected));
    }

    @Test
    void recipePayloadSupportsModdedAbstractContainerScreensImplementingICraftingContainer() throws Exception {
        byte[] bytes = loadClassBytes("dev/shadowsoffire/fastbench/net/RecipePayload$Provider");
        List<String> instanceOfTypes = new ArrayList<>();
        new ClassReader(bytes).accept(new ClassVisitor(Opcodes.ASM9) {
            @Override
            public MethodVisitor visitMethod(int access, String name, String descriptor, String signature, String[] exceptions) {
                if ("handleClient".equals(name)) {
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
        assertTrue(instanceOfTypes.contains("net/minecraft/client/gui/screens/inventory/AbstractContainerScreen"),
                "RecipePayload.Provider.handleClient must handle modded AbstractContainerScreens");
        assertTrue(instanceOfTypes.contains("dev/shadowsoffire/fastbench/api/ICraftingContainer"),
                "RecipePayload.Provider.handleClient must check menu instanceof ICraftingContainer");
    }

    @Test
    void shiftCraftMixinsGuardCraftSlotsBeforeCastingToCraftingInventoryExt() throws Exception {
        for (String mixin : List.of(
                "dev/shadowsoffire/fastbench/mixin/MixinCraftingMenu",
                "dev/shadowsoffire/fastbench/mixin/MixinInventoryMenu",
                "dev/shadowsoffire/fastbench/mixin/MixinBackpackMenu")) {
            byte[] bytes = loadClassBytes(mixin);
            List<String> instanceOfTypes = new ArrayList<>();
            new ClassReader(bytes).accept(new ClassVisitor(Opcodes.ASM9) {
                @Override
                public MethodVisitor visitMethod(int access, String name, String descriptor, String signature, String[] exceptions) {
                    if ("quickMoveStack".equals(name)) {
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
            assertTrue(instanceOfTypes.contains("dev/shadowsoffire/fastbench/util/CraftingInventoryExt"),
                    mixin + ".quickMoveStack must guard craftSlots with instanceof CraftingInventoryExt");
        }
    }

    @Test
    void slotChangedCraftingGridClearsRecipeUsedWhenItemFeatureDisabled() throws Exception {
        byte[] bytes = loadClassBytes("dev/shadowsoffire/fastbench/util/FastBenchUtil");
        AtomicInteger singleArgSetRecipeUsedCalls = new AtomicInteger();
        new ClassReader(bytes).accept(new ClassVisitor(Opcodes.ASM9) {
            @Override
            public MethodVisitor visitMethod(int access, String name, String descriptor, String signature, String[] exceptions) {
                if ("slotChangedCraftingGrid".equals(name)) {
                    return new MethodVisitor(Opcodes.ASM9) {
                        @Override
                        public void visitMethodInsn(int opcode, String owner, String mName, String mDesc, boolean isInterface) {
                            if ("setRecipeUsed".equals(mName)
                                    && "(Lnet/minecraft/world/item/crafting/RecipeHolder;)V".equals(mDesc)) {
                                singleArgSetRecipeUsedCalls.incrementAndGet();
                            }
                        }
                    };
                }
                return null;
            }
        }, 0);
        // 1 clear on !isItemEnabled + 2 normal update branches = >= 3 calls
        assertTrue(singleArgSetRecipeUsedCalls.get() >= 3,
                "slotChangedCraftingGrid must clear result.setRecipeUsed(null) when assembled item is feature-disabled");
    }

    @Test
    void craftResultSlotExtChecksSuperEmptyBeforeBuildingCraftingInput() throws Exception {
        byte[] bytes = loadClassBytes("dev/shadowsoffire/fastbench/util/CraftResultSlotExt");
        List<String> getItemCalls = new ArrayList<>();
        new ClassReader(bytes).accept(new ClassVisitor(Opcodes.ASM9) {
            @Override
            public MethodVisitor visitMethod(int access, String name, String descriptor, String signature, String[] exceptions) {
                if ("getItem".equals(name) && "()Lnet/minecraft/world/item/ItemStack;".equals(descriptor)) {
                    return new MethodVisitor(Opcodes.ASM9) {
                        @Override
                        public void visitMethodInsn(int opcode, String owner, String mName, String mDesc, boolean isInterface) {
                            getItemCalls.add(mName);
                        }
                    };
                }
                return null;
            }
        }, 0);
        int isEmptyIdx = getItemCalls.indexOf("isEmpty");
        int asInputIdx = getItemCalls.indexOf("asCraftInput");
        assertTrue(isEmptyIdx >= 0 && asInputIdx > isEmptyIdx,
                "CraftResultSlotExt.getItem must short-circuit on super.getItem().isEmpty() before asCraftInput()");
    }

    @Test
    void fastBenchConfigFieldsAreVolatileAndSlotUpdateManagerChecksContainsKey() throws Exception {
        for (String fieldName : List.of("removeBookButton", "disableToolTip", "gridUpdateInterval")) {
            var field = dev.shadowsoffire.fastbench.FastBench.class.getDeclaredField(fieldName);
            assertTrue(java.lang.reflect.Modifier.isVolatile(field.getModifiers()),
                    "FastBench." + fieldName + " must be volatile for cross-thread reload visibility");
        }
        byte[] bytes = loadClassBytes("dev/shadowsoffire/fastbench/util/SlotUpdateManager");
        List<String> queueCalls = new ArrayList<>();
        new ClassReader(bytes).accept(new ClassVisitor(Opcodes.ASM9) {
            @Override
            public MethodVisitor visitMethod(int access, String name, String descriptor, String signature, String[] exceptions) {
                if ("queueSlotUpdate".equals(name)) {
                    return new MethodVisitor(Opcodes.ASM9) {
                        @Override
                        public void visitMethodInsn(int opcode, String owner, String mName, String mDesc, boolean isInterface) {
                            queueCalls.add(mName);
                        }
                    };
                }
                return null;
            }
        }, 0);
        assertTrue(queueCalls.contains("containsKey"),
                "SlotUpdateManager.queueSlotUpdate must check containsKey before allocating a Runnable lambda");
    }
}
