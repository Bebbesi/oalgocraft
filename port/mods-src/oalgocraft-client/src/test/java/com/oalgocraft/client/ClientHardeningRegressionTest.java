package com.oalgocraft.client;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.oalgocraft.client.adastra.AdAstraTooltips;
import com.oalgocraft.client.crafting.CraftingConflictUiHandler;
import com.oalgocraft.client.events.CreativeTabEvents;
import com.oalgocraft.client.events.DhSeasonTintEvents;
import com.oalgocraft.client.render.OitRenderTypeGuard;
import java.io.InputStream;
import java.lang.reflect.Method;
import java.util.ArrayList;
import java.util.List;
import java.util.Set;
import java.util.concurrent.ConcurrentHashMap;
import net.minecraft.network.chat.Component;
import net.neoforged.bus.api.SubscribeEvent;
import net.neoforged.neoforge.client.event.ClientPlayerNetworkEvent;
import org.junit.jupiter.api.Test;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassVisitor;
import org.objectweb.asm.MethodVisitor;
import org.objectweb.asm.Opcodes;

final class ClientHardeningRegressionTest {

    @Test
    void worldLeaveCleanupListenersAreSubscribedAcrossClientCaches() throws Exception {
        assertLogoutListener(CreativeTabEvents.class, "onLoggingOut");
        assertLogoutListener(DhSeasonTintEvents.class, "onLoggingOut");
        assertLogoutListener(AdAstraTooltips.class, "clearOnLogout");
        assertLogoutListener(CraftingConflictUiHandler.class, "onLoggingOut");

        // Verify AdAstraTooltips clears pending tooltip state on logout.
        AdAstraTooltips.show(List.of(Component.literal("Energy: 1000 FE")));
        Method clearOnLogout = AdAstraTooltips.class.getDeclaredMethod("clearOnLogout", ClientPlayerNetworkEvent.LoggingOut.class);
        clearOnLogout.setAccessible(true);
        clearOnLogout.invoke(null, new Object[]{null});
        Method takePending = AdAstraTooltips.class.getDeclaredMethod("takePending");
        takePending.setAccessible(true);
        assertTrue(((List<?>) takePending.invoke(null)).isEmpty(), "Pending Ad Astra tooltip must clear on logout");

        // Verify CreativeTabEvents.onLoggingOut clears CreateUnifiedTabRegistry (bytecode check).
        List<String> calls = readMethodCalls("com/oalgocraft/client/events/CreativeTabEvents", "onLoggingOut");
        assertTrue(calls.stream().anyMatch(c -> c.endsWith("CreateUnifiedTabRegistry.clear")),
                "CreativeTabEvents.onLoggingOut must call CreateUnifiedTabRegistry.clear() to release old world ItemStacks");
    }

    @Test
    void oitRenderTypeGuardBoundsLoggedRenderTypeSets() throws Exception {
        Method recordMethod = OitRenderTypeGuard.class.getDeclaredMethod("recordLoggedOnce", Set.class, String.class, int.class);
        recordMethod.setAccessible(true);

        Set<String> set = ConcurrentHashMap.newKeySet();
        assertTrue((boolean) recordMethod.invoke(null, set, "alpha", 3));
        assertFalse((boolean) recordMethod.invoke(null, set, "alpha", 3), "Duplicate key must not re-log");
        assertTrue((boolean) recordMethod.invoke(null, set, "beta", 3));
        assertTrue((boolean) recordMethod.invoke(null, set, "gamma", 3));
        assertFalse((boolean) recordMethod.invoke(null, set, "delta", 3), "Set must stop growing at cap");
        assertFalse((boolean) recordMethod.invoke(null, set, null, 3));
        assertEquals(3, set.size());
    }

    @Test
    void abstractContainerScreenMixinSlotHashIncludesActiveStateAndIdentity() throws Exception {
        List<String> calls = readMethodCalls(
                "com/oalgocraft/client/mixin/AbstractContainerScreenMixin",
                "oalgocraft$slotsMatch");
        assertTrue(calls.stream().anyMatch(c -> c.endsWith("Slot.isActive")),
                "Slot sync check must detect Slot.isActive() changes");
        assertTrue(hasRefCompareInsn(
                "com/oalgocraft/client/mixin/AbstractContainerScreenMixin",
                "oalgocraft$slotsMatch"),
                "Slot sync check must detect replaced Slot instances via pointer identity");
        assertTrue(readMethodCalls(
                "com/oalgocraft/client/mixin/AbstractContainerScreenMixin",
                "oalgocraft$clearSlotSnapshotOnRemoved").stream().anyMatch(c -> c.endsWith("Arrays.fill")),
                "Slot snapshot must clear Slot references on removed()");
    }

    private static boolean hasRefCompareInsn(String internalName, String targetMethod) throws Exception {
        try (InputStream in = ClientHardeningRegressionTest.class.getClassLoader()
                .getResourceAsStream(internalName + ".class")) {
            assertNotNull(in, internalName + ".class must be readable");
            boolean[] found = {false};
            new ClassReader(in.readAllBytes()).accept(new ClassVisitor(Opcodes.ASM9) {
                @Override
                public MethodVisitor visitMethod(int access, String name, String descriptor, String signature, String[] exceptions) {
                    if (targetMethod.equals(name)) {
                        return new MethodVisitor(Opcodes.ASM9) {
                            @Override
                            public void visitJumpInsn(int opcode, org.objectweb.asm.Label label) {
                                if (opcode == Opcodes.IF_ACMPEQ || opcode == Opcodes.IF_ACMPNE) {
                                    found[0] = true;
                                }
                            }
                        };
                    }
                    return null;
                }
            }, 0);
            return found[0];
        }
    }

    private static void assertLogoutListener(Class<?> cls, String methodName) throws Exception {
        Method m = cls.getDeclaredMethod(methodName, ClientPlayerNetworkEvent.LoggingOut.class);
        assertTrue(m.isAnnotationPresent(SubscribeEvent.class),
                cls.getSimpleName() + "." + methodName + " must have @SubscribeEvent");
    }

    private static List<String> readMethodCalls(String internalName, String targetMethod) throws Exception {
        try (InputStream in = ClientHardeningRegressionTest.class.getClassLoader()
                .getResourceAsStream(internalName + ".class")) {
            assertNotNull(in, internalName + ".class must be readable");
            List<String> calls = new ArrayList<>();
            new ClassReader(in.readAllBytes()).accept(new ClassVisitor(Opcodes.ASM9) {
                @Override
                public MethodVisitor visitMethod(int access, String name, String descriptor, String signature, String[] exceptions) {
                    if (targetMethod.equals(name)) {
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
            return calls;
        }
    }
}
