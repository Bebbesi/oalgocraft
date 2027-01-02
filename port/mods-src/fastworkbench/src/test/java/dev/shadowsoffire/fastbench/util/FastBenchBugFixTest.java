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
import java.lang.reflect.Method;
import java.lang.reflect.Modifier;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.function.Predicate;
import java.util.function.Supplier;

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
        assertTrue(shiftCalls.stream().anyMatch(c -> c.endsWith(".asCraftInput") || c.endsWith(".asPositionedCraftInput")),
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
        assertTrue(shiftCalls.contains("equalsSnapshot"),
                "handleShiftCraft must compare exact GridSnapshot state in a single pass instead of hashing slots twice");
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
        for (String commonClass : List.of(
                "dev/shadowsoffire/fastbench/net/RecipePayload",
                "dev/shadowsoffire/fastbench/net/RecipePayload$Provider")) {
            byte[] commonBytes = loadClassBytes(commonClass);
            List<String> clientRefs = new ArrayList<>();
            new ClassReader(commonBytes).accept(new ClassVisitor(Opcodes.ASM9) {
                @Override
                public MethodVisitor visitMethod(int access, String name, String descriptor, String signature, String[] exceptions) {
                    return new MethodVisitor(Opcodes.ASM9) {
                        private void check(String owner) {
                            if (owner != null && owner.startsWith("net/minecraft/client/")) {
                                clientRefs.add(name + " -> " + owner);
                            }
                        }

                        @Override
                        public void visitTypeInsn(int opcode, String type) {
                            check(type);
                        }

                        @Override
                        public void visitFieldInsn(int opcode, String owner, String fName, String fDesc) {
                            check(owner);
                        }

                        @Override
                        public void visitMethodInsn(int opcode, String owner, String mName, String mDesc, boolean isInterface) {
                            check(owner);
                        }
                    };
                }
            }, 0);
            assertTrue(clientRefs.isEmpty(),
                    commonClass + " must not reference net.minecraft.client.* directly: " + clientRefs);
        }

        byte[] helperBytes = loadClassBytes("dev/shadowsoffire/fastbench/net/RecipePayload$ClientScreenHelper");
        List<String> instanceOfTypes = new ArrayList<>();
        new ClassReader(helperBytes).accept(new ClassVisitor(Opcodes.ASM9) {
            @Override
            public MethodVisitor visitMethod(int access, String name, String descriptor, String signature, String[] exceptions) {
                if ("handle".equals(name)) {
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
                "RecipePayload.ClientScreenHelper.handle must handle modded AbstractContainerScreens");
        assertTrue(instanceOfTypes.contains("dev/shadowsoffire/fastbench/api/ICraftingContainer"),
                "RecipePayload.ClientScreenHelper.handle must check menu instanceof ICraftingContainer");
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

    @Test
    void mixinCraftingMenuHonorsCheckChangesAndDropsUnusedAccessShadow() throws Exception {
        byte[] bytes = loadClassBytes("dev/shadowsoffire/fastbench/mixin/MixinCraftingMenu");
        List<String> fields = new ArrayList<>();
        List<String> fieldReads = new ArrayList<>();
        new ClassReader(bytes).accept(new ClassVisitor(Opcodes.ASM9) {
            @Override
            public org.objectweb.asm.FieldVisitor visitField(int access, String name, String descriptor, String signature, Object value) {
                fields.add(name);
                return null;
            }

            @Override
            public MethodVisitor visitMethod(int access, String name, String descriptor, String signature, String[] exceptions) {
                if ("fastbench_rewriteSlotChanges".equals(name)) {
                    return new MethodVisitor(Opcodes.ASM9) {
                        @Override
                        public void visitFieldInsn(int opcode, String owner, String fName, String fDesc) {
                            if (opcode == Opcodes.GETFIELD) {
                                fieldReads.add(owner + "." + fName);
                            }
                        }
                    };
                }
                return null;
            }
        }, 0);
        assertFalse(fields.contains("access"), "Unused @Shadow ContainerLevelAccess access must be removed");
        assertTrue(fieldReads.contains("dev/shadowsoffire/fastbench/util/CraftingInventoryExt.checkChanges"),
                "MixinCraftingMenu.fastbench_rewriteSlotChanges must honor ext.checkChanges");
    }

    @Test
    void slotUpdateManagerCancelPendingReentrancyAndThreadSafety() throws Exception {
        CraftingInventoryExt inv1 = new CraftingInventoryExt(null, 2, 2);
        CraftingInventoryExt inv2 = new CraftingInventoryExt(null, 2, 2);
        AtomicInteger count = new AtomicInteger();

        SlotUpdateManager.enqueueRaw(inv1, count::incrementAndGet);
        SlotUpdateManager.cancelPending(inv1);
        assertEquals(0, SlotUpdateManager.pendingCount());

        // Re-entrant flushPending inside a queued task must not corrupt the reusable drain buffer.
        SlotUpdateManager.enqueueRaw(inv1, () -> {
            count.incrementAndGet();
            SlotUpdateManager.enqueueRaw(inv2, count::incrementAndGet);
            SlotUpdateManager.flushPending();
        });
        assertDoesNotThrow(SlotUpdateManager::flushPending);
        assertEquals(2, count.get());
        assertEquals(0, SlotUpdateManager.pendingCount());

        // Concurrent enqueue + flush smoke test (no ConcurrentModificationException / lost work).
        int perThread = 64;
        CraftingInventoryExt[] invs = new CraftingInventoryExt[perThread * 4];
        for (int i = 0; i < invs.length; i++) {
            invs[i] = new CraftingInventoryExt(null, 2, 2);
        }
        AtomicInteger concurrentRan = new AtomicInteger();
        List<Thread> threads = new ArrayList<>();
        for (int t = 0; t < 4; t++) {
            int base = t * perThread;
            Thread th = new Thread(() -> {
                for (int i = 0; i < perThread; i++) {
                    SlotUpdateManager.enqueueRaw(invs[base + i], concurrentRan::incrementAndGet);
                    if ((i & 7) == 0) {
                        SlotUpdateManager.flushPending();
                    }
                }
            });
            threads.add(th);
            th.start();
        }
        for (Thread th : threads) {
            th.join(5000);
            assertFalse(th.isAlive(), "Worker thread timed out");
        }
        SlotUpdateManager.flushPending();
        assertEquals(invs.length, concurrentRan.get());
    }

    @Test
    void fastBenchUtilHandleShiftCraftAvoidsDoubleCraftingInputAndSyncsRemoteSlot() throws Exception {
        byte[] utilBytes = loadClassBytes("dev/shadowsoffire/fastbench/util/FastBenchUtil");
        List<String> shiftCalls = new ArrayList<>();
        List<String> slotChangedCalls = new ArrayList<>();
        new ClassReader(utilBytes).accept(new ClassVisitor(Opcodes.ASM9) {
            @Override
            public MethodVisitor visitMethod(int access, String name, String descriptor, String signature, String[] exceptions) {
                if ("handleShiftCraft".equals(name) && descriptor.contains("OutputMover")) {
                    return new MethodVisitor(Opcodes.ASM9) {
                        @Override
                        public void visitMethodInsn(int opcode, String owner, String mName, String mDesc, boolean isInterface) {
                            shiftCalls.add(mName);
                        }
                    };
                }
                if ("slotChangedCraftingGrid".equals(name)) {
                    return new MethodVisitor(Opcodes.ASM9) {
                        @Override
                        public void visitMethodInsn(int opcode, String owner, String mName, String mDesc, boolean isInterface) {
                            slotChangedCalls.add(mName);
                        }
                    };
                }
                return null;
            }
        }, 0);
        assertTrue(shiftCalls.contains("asPositionedCraftInput"),
                "handleShiftCraft must build Positioned input once and pass it to CraftResultSlotExt.onTake");
        assertTrue(shiftCalls.contains("cancelPending"),
                "handleShiftCraft must cancel stale queued updates before synchronous resync");
        assertTrue(shiftCalls.contains("equalsSnapshot"),
                "handleShiftCraft must verify exact slot snapshot on equal fingerprint to guard against hash collisions");
        assertTrue(slotChangedCalls.contains("isEmpty"),
                "slotChangedCraftingGrid must short-circuit empty crafting grids before building CraftingInput");
        assertTrue(slotChangedCalls.contains("findRecipeCached"),
                "slotChangedCraftingGrid must use the bounded matrix cache");
        assertTrue(slotChangedCalls.contains("syncRemoteResultSlot"),
                "slotChangedCraftingGrid must synchronize remote result slot to avoid redundant dropped packets");

        byte[] slotBytes = loadClassBytes("dev/shadowsoffire/fastbench/util/CraftResultSlotExt");
        List<String> getItemCalls = new ArrayList<>();
        List<String> checkAchCalls = new ArrayList<>();
        AtomicInteger getItemInRemove = new AtomicInteger();
        new ClassReader(slotBytes).accept(new ClassVisitor(Opcodes.ASM9) {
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
                if ("remove".equals(name)) {
                    return new MethodVisitor(Opcodes.ASM9) {
                        @Override
                        public void visitMethodInsn(int opcode, String owner, String mName, String mDesc, boolean isInterface) {
                            if ("getItem".equals(mName)) {
                                getItemInRemove.incrementAndGet();
                            }
                        }
                    };
                }
                if ("checkTakeAchievements".equals(name)) {
                    return new MethodVisitor(Opcodes.ASM9) {
                        @Override
                        public void visitMethodInsn(int opcode, String owner, String mName, String mDesc, boolean isInterface) {
                            checkAchCalls.add(mName);
                        }
                    };
                }
                return null;
            }
        }, 0);
        assertEquals(1, getItemInRemove.get(), "CraftResultSlotExt.remove must call getItem() once instead of 3x");
        assertTrue(getItemCalls.contains("matches") && getItemCalls.contains("capture"),
                "CraftResultSlotExt.getItem must validate against cached GridSnapshot before rebuilding CraftingInput");
        assertEquals(1, checkAchCalls.stream().filter("getRecipeUsed"::equals).count(),
                "checkTakeAchievements must reuse local recipe instead of calling getRecipeUsed() twice");
        assertTrue(checkAchCalls.contains("contains"),
                "checkTakeAchievements must check recipe book before allocating SingletonSet in awardRecipes");
    }

    @Test
    void fastBenchUtilRecipeCacheBoundsAndEpochInvalidation() {
        FastBenchUtil.clearRecipeCache();
        Object accessA = new Object();
        Object mapA = new Object();
        Object accessB = new Object();
        Object mapB = new Object();
        FastBenchUtil.MatrixKey key0 = new FastBenchUtil.MatrixKey();
        FastBenchUtil.cachePutForTest(accessA, mapA, key0, "sentinel-0");
        assertEquals("sentinel-0", FastBenchUtil.cacheLookupForTest(accessA, mapA, key0));
        assertEquals(1, FastBenchUtil.recipeCacheSize());

        // Epoch change (reload / new RecipeMap) clears cached entries automatically.
        assertNull(FastBenchUtil.cacheLookupForTest(accessB, mapB, key0));
        assertEquals(0, FastBenchUtil.recipeCacheSize());

        // Bounded LRU eviction prevents unbounded growth past RECIPE_CACHE_CAPACITY.
        FastBenchUtil.MatrixKey oldest = FastBenchUtil.MatrixKey.syntheticForTest(2, 2, 0);
        for (int i = 0; i < FastBenchUtil.RECIPE_CACHE_CAPACITY + 25; i++) {
            FastBenchUtil.MatrixKey k = FastBenchUtil.MatrixKey.syntheticForTest(2, 2, i);
            FastBenchUtil.cachePutForTest(accessB, mapB, k, "val-" + i);
        }
        assertEquals(FastBenchUtil.RECIPE_CACHE_CAPACITY, FastBenchUtil.recipeCacheSize());
        assertNull(FastBenchUtil.cacheLookupForTest(accessB, mapB, oldest),
                "Oldest LRU entry must be evicted once capacity is exceeded");
        FastBenchUtil.MatrixKey newest = FastBenchUtil.MatrixKey.syntheticForTest(2, 2, FastBenchUtil.RECIPE_CACHE_CAPACITY + 24);
        assertEquals("val-" + (FastBenchUtil.RECIPE_CACHE_CAPACITY + 24),
                FastBenchUtil.cacheLookupForTest(accessB, mapB, newest));
        FastBenchUtil.clearRecipeCache();
        assertEquals(0, FastBenchUtil.recipeCacheSize());
    }

    @Test
    void craftingInventoryExtSnapshotCopyAndRevisionBumping() {
        AbstractContainerMenu dummyMenu = new AbstractContainerMenu(null, 1) {
            @Override
            public ItemStack quickMoveStack(Player player, int index) {
                return ItemStack.EMPTY;
            }

            @Override
            public boolean stillValid(Player player) {
                return true;
            }
        };
        CraftingInventoryExt inv = new CraftingInventoryExt(dummyMenu, 2, 2);
        assertEquals(0, inv.revision);
        assertSame(dummyMenu, inv.getParentMenu());
        CraftingInventoryExt.GridSnapshot empty1 = new CraftingInventoryExt.GridSnapshot();
        CraftingInventoryExt.GridSnapshot empty2 = new CraftingInventoryExt.GridSnapshot();
        empty1.capture(inv);
        empty2.copyFrom(empty1);
        assertTrue(empty1.equalsSnapshot(empty2));
        inv.clearContent();
        assertEquals(1, inv.revision);
        inv.setItem(0, ItemStack.EMPTY);
        assertEquals(2, inv.revision);
        assertTrue(empty1.matches(inv));
        assertTrue(empty1.equalsSnapshot(empty2));
    }

    @Test
    void explicitSelectionAlwaysBeatsOldRecipeAndGlobalCacheWithoutCachePollution() throws Exception {
        AtomicInteger cacheLookups = new AtomicInteger();

        // Explicit recipe hint beats everything and never touches the global cache.
        assertEquals("hint:recipe_b", FastBenchUtil.selectRecipeByPrecedence(
                "hint:recipe_b",
                "conflict:recipe_c",
                "polymorph:recipe_d",
                "old:recipe_a",
                () -> {
                    cacheLookups.incrementAndGet();
                    return "cache:recipe_z";
                }));
        assertEquals(0, cacheLookups.get());

        // External conflict resolver (CraftingConflictManager) beats Polymorph, oldRecipe, and global cache.
        assertEquals("conflict:recipe_c", FastBenchUtil.selectRecipeByPrecedence(
                null,
                "conflict:recipe_c",
                "polymorph:recipe_d",
                "old:recipe_a",
                () -> {
                    cacheLookups.incrementAndGet();
                    return "cache:recipe_z";
                }));
        assertEquals(0, cacheLookups.get());

        // Polymorph selection beats oldRecipe and global cache.
        assertEquals("polymorph:recipe_d", FastBenchUtil.selectRecipeByPrecedence(
                null,
                null,
                "polymorph:recipe_d",
                "old:recipe_a",
                () -> {
                    cacheLookups.incrementAndGet();
                    return "cache:recipe_z";
                }));
        assertEquals(0, cacheLookups.get());

        // Two players sharing the same matrix pattern with distinct explicit selections never override each other.
        String playerASelection = FastBenchUtil.selectRecipeByPrecedence(
                null, "mod:oak_trapdoor", null, "mod:oak_door",
                () -> {
                    cacheLookups.incrementAndGet();
                    return "mod:oak_door";
                });
        String playerBSelection = FastBenchUtil.selectRecipeByPrecedence(
                null, "mod:oak_chest", null, "mod:oak_door",
                () -> {
                    cacheLookups.incrementAndGet();
                    return "mod:oak_door";
                });
        assertEquals("mod:oak_trapdoor", playerASelection);
        assertEquals("mod:oak_chest", playerBSelection);
        assertEquals(0, cacheLookups.get());

        // Fallback when no explicit selection exists: oldRecipe -> globalCacheLookup.
        assertEquals("old:recipe_a", FastBenchUtil.selectRecipeByPrecedence(
                null, null, null, "old:recipe_a",
                () -> {
                    cacheLookups.incrementAndGet();
                    return "cache:recipe_z";
                }));
        assertEquals(0, cacheLookups.get());

        assertEquals("cache:recipe_z", FastBenchUtil.selectRecipeByPrecedence(
                null, null, null, null,
                () -> {
                    cacheLookups.incrementAndGet();
                    return "cache:recipe_z";
                }));
        assertEquals(1, cacheLookups.get());

        // Bytecode check: MixinCraftingMenu preserves recipeHint on CraftingInventoryExt, and
        // FastBenchUtil checks resolveExplicitRecipe before findRecipeCached and before shift-craft.
        byte[] mixinBytes = loadClassBytes("dev/shadowsoffire/fastbench/mixin/MixinCraftingMenu");
        List<String> mixinCalls = new ArrayList<>();
        new ClassReader(mixinBytes).accept(new ClassVisitor(Opcodes.ASM9) {
            @Override
            public MethodVisitor visitMethod(int access, String name, String descriptor, String signature, String[] exceptions) {
                if ("fastbench_rewriteSlotChanges".equals(name)) {
                    return new MethodVisitor(Opcodes.ASM9) {
                        @Override
                        public void visitMethodInsn(int opcode, String owner, String mName, String mDesc, boolean isInterface) {
                            mixinCalls.add(mName);
                        }
                    };
                }
                return null;
            }
        }, 0);
        assertTrue(mixinCalls.contains("setExplicitRecipeHint"),
                "MixinCraftingMenu.fastbench_rewriteSlotChanges must preserve recipeHint on CraftingInventoryExt");

        byte[] utilBytes = loadClassBytes("dev/shadowsoffire/fastbench/util/FastBenchUtil");
        List<String> slotChangedOrder = new ArrayList<>();
        List<String> shiftCalls = new ArrayList<>();
        new ClassReader(utilBytes).accept(new ClassVisitor(Opcodes.ASM9) {
            @Override
            public MethodVisitor visitMethod(int access, String name, String descriptor, String signature, String[] exceptions) {
                if ("slotChangedCraftingGrid".equals(name)) {
                    return new MethodVisitor(Opcodes.ASM9) {
                        @Override
                        public void visitMethodInsn(int opcode, String owner, String mName, String mDesc, boolean isInterface) {
                            slotChangedOrder.add(mName);
                        }
                    };
                }
                if ("handleShiftCraft".equals(name) && descriptor.contains("OutputMover")) {
                    return new MethodVisitor(Opcodes.ASM9) {
                        @Override
                        public void visitMethodInsn(int opcode, String owner, String mName, String mDesc, boolean isInterface) {
                            shiftCalls.add(mName);
                        }
                    };
                }
                return null;
            }
        }, 0);
        int explicitIdx = slotChangedOrder.indexOf("resolveExplicitRecipe");
        int cachedIdx = slotChangedOrder.indexOf("findRecipeCached");
        assertTrue(explicitIdx >= 0 && cachedIdx > explicitIdx,
                "FastBenchUtil.slotChangedCraftingGrid must resolve explicit player selection before findRecipeCached");
        assertTrue(shiftCalls.contains("syncExplicitSelectionBeforeShiftCraft"),
                "FastBenchUtil.handleShiftCraft must sync explicit player selection before shift-crafting");

        // CraftingInventoryExt hint lifecycle: set, read, consume, and clearContent reset.
        CraftingInventoryExt inv = new CraftingInventoryExt(null, 3, 3);
        assertNull(inv.getExplicitRecipeHint());
        assertNull(inv.consumeExplicitRecipeHint());
        inv.clearContent();
        assertNull(inv.getExplicitRecipeHint());

        // Explicit resolver registration round-trips cleanly.
        FastBenchUtil.ExplicitRecipeResolver prev = FastBenchUtil.getExplicitRecipeResolver();
        try {
            FastBenchUtil.ExplicitRecipeResolver stub = (level, player, matrix, input, old) -> null;
            FastBenchUtil.setExplicitRecipeResolver(stub);
            assertSame(stub, FastBenchUtil.getExplicitRecipeResolver());
        } finally {
            FastBenchUtil.setExplicitRecipeResolver(prev);
        }

        // Minor nits from audit: consumeExplicitRecipeHint must be public and resolveExplicitRecipe must use selectRecipeByPrecedence.
        Method consumeMethod = CraftingInventoryExt.class.getDeclaredMethod("consumeExplicitRecipeHint");
        assertTrue(Modifier.isPublic(consumeMethod.getModifiers()),
                "CraftingInventoryExt.consumeExplicitRecipeHint() must be public");

        List<String> resolveCalls = new ArrayList<>();
        new ClassReader(utilBytes).accept(new ClassVisitor(Opcodes.ASM9) {
            @Override
            public MethodVisitor visitMethod(int access, String name, String descriptor, String signature, String[] exceptions) {
                if ("resolveExplicitSelection".equals(name) || "resolveExplicitRecipe".equals(name)) {
                    return new MethodVisitor(Opcodes.ASM9) {
                        @Override
                        public void visitMethodInsn(int opcode, String owner, String mName, String mDesc, boolean isInterface) {
                            resolveCalls.add(mName);
                        }
                    };
                }
                return null;
            }
        }, 0);
        assertTrue(resolveCalls.contains("getExplicitRecipeHintRaw"),
                "resolveExplicitSelection must read revisioned explicitRecipeHint instead of one-shot consuming it");
        assertFalse(resolveCalls.contains("consumeExplicitRecipeHint"),
                "resolveExplicitSelection must not one-shot consume explicitRecipeHint");
        assertTrue(resolveCalls.contains("selectRecipeByPrecedence"),
                "resolveExplicitSelection must delegate precedence ordering to selectRecipeByPrecedence");
    }

    private static final class TestCraftingInventoryExt extends CraftingInventoryExt {
        boolean empty = false;

        TestCraftingInventoryExt(AbstractContainerMenu menu) {
            super(menu, 3, 3);
        }

        @Override
        public boolean isEmpty() {
            return this.empty;
        }
    }

    private static AbstractContainerMenu dummyMenu() {
        return new AbstractContainerMenu(null, 7) {
            @Override
            public ItemStack quickMoveStack(Player player, int index) {
                return ItemStack.EMPTY;
            }

            @Override
            public boolean stillValid(Player player) {
                return true;
            }
        };
    }

    /**
     * Simulates the exact effective recipe that {@link FastBenchUtil#handleShiftCraft} crafts:
     * {@code syncExplicitSelectionBeforeShiftCraft} calls {@code resolveShiftCraftSelection} and
     * only replaces {@code currentRecipe} when a non-null override is returned.
     */
    private static String effectiveShiftCraftRecipe(
            CraftingInventoryExt matrix,
            String currentRecipe,
            boolean hasResultOutput,
            boolean hasExplicitResolver,
            Supplier<String> resolverLookup,
            Supplier<String> polymorphLookup,
            Predicate<String> matchesFn) {
        String override = FastBenchUtil.resolveShiftCraftSelection(
                matrix, currentRecipe, hasResultOutput, hasExplicitResolver, resolverLookup, polymorphLookup, matchesFn);
        return override != null ? override : currentRecipe;
    }

    @Test
    void handleShiftCraftNeverClobbersConflictManagerOrRecipeBookWithStalePolymorph() throws Exception {
        String stalePolymorphA = "moda:stale_oak_door";
        String selectedRecipeB = "modb:selected_oak_trapdoor";
        AtomicBoolean recipeBMatches = new AtomicBoolean(true);
        Predicate<String> matchesFn =
                id -> stalePolymorphA.equals(id) || (selectedRecipeB.equals(id) && recipeBMatches.get());
        Supplier<String> stalePolymorphLookup = () -> stalePolymorphA;

        // 1. CraftingConflictManager registered via setExplicitRecipeResolver selected B while Polymorph holds stale A.
        //    handleShiftCraft MUST craft B (never A), whether craftResult starts on B or even on stale A.
        TestCraftingInventoryExt matrix1 = new TestCraftingInventoryExt(dummyMenu());
        Supplier<String> conflictManagerResolver = () -> selectedRecipeB;
        assertEquals(selectedRecipeB, effectiveShiftCraftRecipe(
                matrix1, selectedRecipeB, true, true, conflictManagerResolver, stalePolymorphLookup, matchesFn),
                "handleShiftCraft must craft resolver-selected recipe B, never stale Polymorph A");
        assertEquals(selectedRecipeB, effectiveShiftCraftRecipe(
                matrix1, stalePolymorphA, true, true, conflictManagerResolver, stalePolymorphLookup, matchesFn),
                "handleShiftCraft must override stale recipe A with resolver-selected recipe B");

        // 2. Vanilla Recipe Book hint selected B (without external resolver), first lookup runs for slotChangedCraftingGrid,
        //    then handleShiftCraft runs while Polymorph holds stale A -> revisioned hint survives first lookup and crafts B.
        TestCraftingInventoryExt matrix2 = new TestCraftingInventoryExt(dummyMenu());
        matrix2.setExplicitRecipeHintRaw(selectedRecipeB);
        assertEquals(selectedRecipeB, FastBenchUtil.resolveExplicitSelection(
                matrix2, false, true, null, stalePolymorphLookup, matchesFn),
                "First lookup (slotChangedCraftingGrid) must honor Recipe Book hint B over stale Polymorph A");
        assertEquals(selectedRecipeB, matrix2.getExplicitRecipeHintRaw(),
                "explicitRecipeHint must remain valid for the same inv.revision after first lookup");

        assertEquals(selectedRecipeB, effectiveShiftCraftRecipe(
                matrix2, selectedRecipeB, true, false, null, stalePolymorphLookup, matchesFn),
                "handleShiftCraft must craft Recipe Book hint B after first lookup, never stale Polymorph A");
        assertEquals(selectedRecipeB, effectiveShiftCraftRecipe(
                matrix2, stalePolymorphA, true, false, null, stalePolymorphLookup, matchesFn),
                "Immediate shift-craft after Recipe Book click must craft B, never stale Polymorph A");

        // 3. Already-resolved matching recipe B on craftResult (e.g. set by CraftingConflictManager @At(HEAD))
        //    with no hint, no resolver, and no pending update -> stale Polymorph A MUST NOT clobber B.
        TestCraftingInventoryExt matrix3 = new TestCraftingInventoryExt(dummyMenu());
        assertNull(FastBenchUtil.resolveShiftCraftSelection(
                        matrix3, selectedRecipeB, true, false, null, stalePolymorphLookup, matchesFn),
                "Polymorph fallback must be suppressed when craftResult already holds matching recipe B without pending updates");
        assertEquals(selectedRecipeB, effectiveShiftCraftRecipe(
                matrix3, selectedRecipeB, true, false, null, stalePolymorphLookup, matchesFn),
                "handleShiftCraft must craft already-resolved recipe B, never stale Polymorph A");

        // 4. Polymorph fallback truth table: blocked whenever explicitRecipeResolver != null or
        //    (currentMatches && !hasPendingSlotUpdate); allowed in standalone FastBench when pending or mismatched.
        assertFalse(FastBenchUtil.shouldAllowPolymorphFallbackForShiftCraft(true, true, false));
        assertFalse(FastBenchUtil.shouldAllowPolymorphFallbackForShiftCraft(true, true, true));
        assertFalse(FastBenchUtil.shouldAllowPolymorphFallbackForShiftCraft(false, true, false));
        assertFalse(FastBenchUtil.shouldAllowPolymorphFallbackForShiftCraft(false, true, true));
        assertFalse(FastBenchUtil.shouldAllowPolymorphFallbackForShiftCraft(true, false, false));
        assertTrue(FastBenchUtil.shouldAllowPolymorphFallbackForShiftCraft(true, false, true));
        assertTrue(FastBenchUtil.shouldAllowPolymorphFallbackForShiftCraft(false, false, false));
        assertTrue(FastBenchUtil.shouldAllowPolymorphFallbackForShiftCraft(false, false, true));

        // Standalone FastBench + Polymorph WITH a queued pending update (no hint, no resolver) still resolves Polymorph.
        TestCraftingInventoryExt matrix4 = new TestCraftingInventoryExt(dummyMenu());
        SlotUpdateManager.enqueueRaw(matrix4, () -> {});
        try {
            assertTrue(SlotUpdateManager.hasPending(matrix4));
            assertEquals(stalePolymorphA, effectiveShiftCraftRecipe(
                    matrix4, selectedRecipeB, true, false, null, stalePolymorphLookup, matchesFn),
                    "Standalone FastBench + Polymorph with pending update and no hint/resolver should apply Polymorph selection");
        } finally {
            SlotUpdateManager.cancelPending(matrix4);
        }
        assertFalse(SlotUpdateManager.hasPending(matrix4));

        // 5. Partial shift-craft hint restoration keeps active Recipe Book hint B anchored at the new revision
        //    when ingredients remain and still match, and clears when the grid empties or stops matching.
        TestCraftingInventoryExt matrix5 = new TestCraftingInventoryExt(dummyMenu());
        matrix5.setExplicitRecipeHintRaw(selectedRecipeB);
        matrix5.revision++; // Simulates onTake removing 1 set of ingredients while planks remain
        assertNull(matrix5.getExplicitRecipeHintRaw(), "Grid mutation during onTake clears previous revision hint");
        FastBenchUtil.restoreExplicitHintAfterPartialShiftCraft(matrix5, selectedRecipeB, matchesFn);
        assertEquals(selectedRecipeB, matrix5.getExplicitRecipeHintRaw(),
                "Partial shift-craft with remaining matching ingredients must preserve active hint B over stale Polymorph A");

        // Empty grid after full shift-craft must not restore the hint.
        matrix5.empty = true;
        matrix5.revision++;
        FastBenchUtil.restoreExplicitHintAfterPartialShiftCraft(matrix5, selectedRecipeB, matchesFn);
        assertNull(matrix5.getExplicitRecipeHintRaw(), "Emptied grid must not retain explicitRecipeHint");

        // Non-matching remaining grid must not restore the hint.
        matrix5.empty = false;
        recipeBMatches.set(false);
        matrix5.revision++;
        FastBenchUtil.restoreExplicitHintAfterPartialShiftCraft(matrix5, selectedRecipeB, matchesFn);
        assertNull(matrix5.getExplicitRecipeHintRaw(), "Non-matching remaining grid must not retain explicitRecipeHint");
        recipeBMatches.set(true);

        // 6. Revision-keyed explicitRecipeHint automatically invalidates on grid mutations & public consume works.
        CraftingInventoryExt matrix6 = new CraftingInventoryExt(dummyMenu(), 3, 3);
        matrix6.setExplicitRecipeHintRaw(selectedRecipeB);
        assertEquals(selectedRecipeB, matrix6.getExplicitRecipeHintRaw());
        assertEquals(selectedRecipeB, matrix6.getExplicitRecipeHintRaw(), "Repeated reads at same revision must preserve hint");
        assertEquals(selectedRecipeB, matrix6.consumeExplicitRecipeHintRaw(), "consumeExplicitRecipeHint must return valid hint");
        assertNull(matrix6.getExplicitRecipeHintRaw(), "consumeExplicitRecipeHint must clear hint");

        matrix6.setExplicitRecipeHintRaw(selectedRecipeB);
        matrix6.setItem(0, ItemStack.EMPTY);
        assertNull(matrix6.getExplicitRecipeHintRaw(), "setItem must invalidate revision-keyed explicitRecipeHint");

        matrix6.setExplicitRecipeHintRaw(selectedRecipeB);
        matrix6.clearContent();
        assertNull(matrix6.getExplicitRecipeHintRaw(), "clearContent must invalidate revision-keyed explicitRecipeHint");

        matrix6.setExplicitRecipeHintRaw(selectedRecipeB);
        matrix6.revision++;
        assertNull(matrix6.getExplicitRecipeHintRaw(), "Revision bump (e.g. removeItem/removeItemNoUpdate) must invalidate hint");
        assertNull(matrix6.consumeExplicitRecipeHintRaw(), "consumeExplicitRecipeHint must return null for stale revision");

        // 7. Bytecode check: handleShiftCraft calls syncExplicitSelectionBeforeShiftCraft -> resolveShiftCraftSelection
        //    and restores active hint before post-craft slotChangedCraftingGrid.
        byte[] utilBytes = loadClassBytes("dev/shadowsoffire/fastbench/util/FastBenchUtil");
        List<String> syncCalls = new ArrayList<>();
        List<String> shiftCalls = new ArrayList<>();
        new ClassReader(utilBytes).accept(new ClassVisitor(Opcodes.ASM9) {
            @Override
            public MethodVisitor visitMethod(int access, String name, String descriptor, String signature, String[] exceptions) {
                if ("syncExplicitSelectionBeforeShiftCraft".equals(name)) {
                    return new MethodVisitor(Opcodes.ASM9) {
                        @Override
                        public void visitMethodInsn(int opcode, String owner, String mName, String mDesc, boolean isInterface) {
                            syncCalls.add(mName);
                        }
                    };
                }
                if ("handleShiftCraft".equals(name) && descriptor.contains("OutputMover")) {
                    return new MethodVisitor(Opcodes.ASM9) {
                        @Override
                        public void visitMethodInsn(int opcode, String owner, String mName, String mDesc, boolean isInterface) {
                            shiftCalls.add(mName);
                        }
                    };
                }
                return null;
            }
        }, 0);
        assertTrue(syncCalls.contains("resolveShiftCraftSelection"),
                "syncExplicitSelectionBeforeShiftCraft must delegate to resolveShiftCraftSelection");
        assertTrue(shiftCalls.contains("restoreExplicitHintAfterPartialShiftCraft"),
                "handleShiftCraft must restore active explicit hint on partial shift-craft before resync");
    }
}
