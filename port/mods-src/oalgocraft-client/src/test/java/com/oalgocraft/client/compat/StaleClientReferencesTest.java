package com.oalgocraft.client.compat;

import static org.junit.jupiter.api.Assertions.assertDoesNotThrow;
import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertSame;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.oalgocraft.client.compat.StaleClientReferences.Cleanup;
import com.oalgocraft.client.compat.StaleClientReferences.Target;
import java.lang.ref.SoftReference;
import java.lang.ref.WeakReference;
import java.lang.reflect.Proxy;
import java.util.ArrayList;
import java.util.Collections;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.concurrent.atomic.AtomicInteger;
import net.minecraft.world.level.LevelAccessor;
import net.neoforged.bus.api.BusBuilder;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.client.event.ClientPlayerNetworkEvent;
import net.neoforged.neoforge.event.level.LevelEvent;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;

final class StaleClientReferencesTest {
    static final class FakeBlockEntity {
        private Object level = "old-client-level";
        private int setLevelCalls;

        public void setLevel(Object level) {
            this.level = level;
            this.setLevelCalls++;
        }

        Object getLevel() {
            return level;
        }

        int getSetLevelCalls() {
            return setLevelCalls;
        }
    }

    static final class LeakyClientMod {
        private static Object directRef;
        private static WeakReference<Object> weakRef;
        private static WeakReference<Object> nullWeakRef;
        private static WeakReference<Object> emptyWeakRef;
        private static final Object FINAL_WEAK_ANCHOR = new Object();
        private static final WeakReference<Object> FINAL_WEAK_REF = new WeakReference<>(FINAL_WEAK_ANCHOR);
        private static SoftReference<Object> softRef;
        private static Object boxedWeakRef;
        private static final Object FINAL_DIRECT = "constant";
        private static int primitiveField = 7;

        private static final Map<String, Object> CACHE_MAP = new HashMap<>();
        private static final Map<String, Object> UNMODIFIABLE_EMPTY_MAP = Map.of();
        private static final Map<String, Object> UNMODIFIABLE_NON_EMPTY_MAP = Map.of("k", "v");
        private static WeakReference<Map<String, Object>> weakMapRef;
        private static Map<String, Object> nullMap;

        private static final List<Object> ACTIVE_LIST = new ArrayList<>();
        private static List<Object> nullList;

        private static FakeBlockEntity directBlockEntity;
        private static WeakReference<FakeBlockEntity> weakBlockEntityRef;
        private static FakeBlockEntity nullBlockEntity;

        private static final AtomicInteger DISSOCIATE_CALLS = new AtomicInteger();
        private static final Holder HOLDER = new Holder();

        static void dissociate() {
            DISSOCIATE_CALLS.incrementAndGet();
        }

        static void explodingCleanup() {
            throw new IllegalStateException("boom");
        }

        static void linkErrorCleanup() {
            throw new NoClassDefFoundError("simulated/MissingDep");
        }
    }

    static final class Holder {
        private Object nestedRef = "nested";
    }

    /** Class whose static initializer fails to prove linkage errors are swallowed cleanly. */
    static final class FailingInitMod {
        static Object field;

        static {
            if (true) {
                throw new IllegalStateException("clinit failure");
            }
        }
    }

    private Object strongAnchor;
    private Map<String, Object> weakMapAnchor;
    private FakeBlockEntity weakBeAnchor;

    @BeforeEach
    void reset() {
        strongAnchor = new Object();
        LeakyClientMod.directRef = strongAnchor;
        LeakyClientMod.weakRef = new WeakReference<>(strongAnchor);
        LeakyClientMod.nullWeakRef = null;
        LeakyClientMod.emptyWeakRef = new WeakReference<>(null);
        LeakyClientMod.softRef = new SoftReference<>(strongAnchor);
        LeakyClientMod.boxedWeakRef = new WeakReference<>(strongAnchor);

        LeakyClientMod.CACHE_MAP.clear();
        LeakyClientMod.CACHE_MAP.put("entity", "stale");
        weakMapAnchor = new HashMap<>();
        weakMapAnchor.put("sublevel", "stale");
        LeakyClientMod.weakMapRef = new WeakReference<>(weakMapAnchor);
        LeakyClientMod.nullMap = null;

        LeakyClientMod.ACTIVE_LIST.clear();
        LeakyClientMod.ACTIVE_LIST.add("platform");
        LeakyClientMod.nullList = null;

        LeakyClientMod.directBlockEntity = new FakeBlockEntity();
        weakBeAnchor = new FakeBlockEntity();
        LeakyClientMod.weakBlockEntityRef = new WeakReference<>(weakBeAnchor);
        LeakyClientMod.nullBlockEntity = null;

        LeakyClientMod.DISSOCIATE_CALLS.set(0);
        LeakyClientMod.HOLDER.nestedRef = "nested";
    }

    private static Target target(String member, Cleanup cleanup) {
        return new Target(LeakyClientMod.class.getName(), member, cleanup);
    }

    @Test
    void dispatchesAllCleanupModesReflectively() {
        int released = StaleClientReferences.release(List.of(
                target("directRef", Cleanup.SET_NULL),
                target("CACHE_MAP", Cleanup.CLEAR_MAP),
                target("ACTIVE_LIST", Cleanup.CLEAR_COLLECTION),
                target("directBlockEntity", Cleanup.CLEAR_BLOCK_ENTITY_LEVEL),
                target("dissociate", Cleanup.INVOKE_STATIC),
                target("HOLDER.nestedRef", Cleanup.SET_NULL)));

        assertEquals(6, released);
        assertNull(LeakyClientMod.directRef);
        assertTrue(LeakyClientMod.CACHE_MAP.isEmpty());
        assertTrue(LeakyClientMod.ACTIVE_LIST.isEmpty());
        assertNull(LeakyClientMod.directBlockEntity.getLevel());
        assertEquals(1, LeakyClientMod.directBlockEntity.getSetLevelCalls());
        assertEquals(1, LeakyClientMod.DISSOCIATE_CALLS.get());
        assertNull(LeakyClientMod.HOLDER.nestedRef);
    }

    @Test
    void clearsWeakAndSoftReferencesWithoutNullingWrapperField() {
        WeakReference<Object> originalWeak = LeakyClientMod.weakRef;
        WeakReference<Object> originalFinalWeak = LeakyClientMod.FINAL_WEAK_REF;
        SoftReference<Object> originalSoft = LeakyClientMod.softRef;
        Object originalBoxed = LeakyClientMod.boxedWeakRef;
        WeakReference<Map<String, Object>> originalWeakMap = LeakyClientMod.weakMapRef;
        WeakReference<FakeBlockEntity> originalWeakBe = LeakyClientMod.weakBlockEntityRef;

        assertNotNull(originalFinalWeak.get());
        int released = StaleClientReferences.release(List.of(
                target("weakRef", Cleanup.SET_NULL),
                target("FINAL_WEAK_REF", Cleanup.SET_NULL),
                target("nullWeakRef", Cleanup.SET_NULL),
                target("emptyWeakRef", Cleanup.SET_NULL),
                target("softRef", Cleanup.SET_NULL),
                target("boxedWeakRef", Cleanup.SET_NULL),
                target("weakMapRef", Cleanup.CLEAR_MAP),
                target("weakBlockEntityRef", Cleanup.CLEAR_BLOCK_ENTITY_LEVEL)));

        assertEquals(6, released);
        // Wrappers stay non-null so mods calling field.get() never hit NPE, while referents are cleared.
        assertSame(originalWeak, LeakyClientMod.weakRef);
        assertNull(LeakyClientMod.weakRef.get());
        assertSame(originalFinalWeak, LeakyClientMod.FINAL_WEAK_REF);
        assertNull(LeakyClientMod.FINAL_WEAK_REF.get());
        assertNull(LeakyClientMod.nullWeakRef);
        assertNull(LeakyClientMod.emptyWeakRef.get());
        assertSame(originalSoft, LeakyClientMod.softRef);
        assertNull(LeakyClientMod.softRef.get());
        assertSame(originalBoxed, LeakyClientMod.boxedWeakRef);
        assertNull(((WeakReference<?>) LeakyClientMod.boxedWeakRef).get());

        assertSame(originalWeakMap, LeakyClientMod.weakMapRef);
        assertTrue(weakMapAnchor.isEmpty());

        assertSame(originalWeakBe, LeakyClientMod.weakBlockEntityRef);
        assertNotNull(LeakyClientMod.weakBlockEntityRef.get());
        assertNull(weakBeAnchor.getLevel());
        assertEquals(1, weakBeAnchor.getSetLevelCalls());
    }

    @Test
    void isIdempotentAcrossRepeatedReleases() {
        List<Target> targets = List.of(
                target("directRef", Cleanup.SET_NULL),
                target("weakRef", Cleanup.SET_NULL),
                target("CACHE_MAP", Cleanup.CLEAR_MAP),
                target("ACTIVE_LIST", Cleanup.CLEAR_COLLECTION),
                target("directBlockEntity", Cleanup.CLEAR_BLOCK_ENTITY_LEVEL),
                target("dissociate", Cleanup.INVOKE_STATIC));

        int first = StaleClientReferences.release(targets);
        assertEquals(6, first);

        int second = assertDoesNotThrow(() -> StaleClientReferences.release(targets));
        // Only directBlockEntity (reflective POJO without getLevel check) and dissociate run again cleanly.
        assertEquals(2, second);
        assertNull(LeakyClientMod.directRef);
        assertNull(LeakyClientMod.weakRef.get());
        assertTrue(LeakyClientMod.CACHE_MAP.isEmpty());
        assertTrue(LeakyClientMod.ACTIVE_LIST.isEmpty());
        assertNull(LeakyClientMod.directBlockEntity.getLevel());
        assertEquals(2, LeakyClientMod.DISSOCIATE_CALLS.get());
    }

    @Test
    void toleratesMissingClassesRenamedFieldsLinkageErrorsAndExceptions() {
        ClassLoader brokenLoader = new ClassLoader(getClass().getClassLoader()) {
            @Override
            protected Class<?> loadClass(String name, boolean resolve) throws ClassNotFoundException {
                if ("simulated.NoClassDefTarget".equals(name)) {
                    throw new NoClassDefFoundError("simulated/MissingTransitiveClass");
                }
                return super.loadClass(name, resolve);
            }
        };

        List<Target> targets = List.of(
                new Target("not.installed.ClientMod", "field", Cleanup.SET_NULL),
                new Target("simulated.NoClassDefTarget", "field", Cleanup.SET_NULL),
                new Target(FailingInitMod.class.getName(), "field", Cleanup.SET_NULL),
                target("missingField", Cleanup.SET_NULL),
                target("missingMethod", Cleanup.INVOKE_STATIC),
                target("FINAL_DIRECT", Cleanup.SET_NULL),
                target("primitiveField", Cleanup.SET_NULL),
                target("nullMap", Cleanup.CLEAR_MAP),
                target("nullList", Cleanup.CLEAR_COLLECTION),
                target("nullBlockEntity", Cleanup.CLEAR_BLOCK_ENTITY_LEVEL),
                target("UNMODIFIABLE_EMPTY_MAP", Cleanup.CLEAR_MAP),
                target("UNMODIFIABLE_NON_EMPTY_MAP", Cleanup.CLEAR_MAP),
                target("explodingCleanup", Cleanup.INVOKE_STATIC),
                target("linkErrorCleanup", Cleanup.INVOKE_STATIC),
                target("CACHE_MAP", Cleanup.CLEAR_MAP));

        int released = assertDoesNotThrow(() -> StaleClientReferences.release(targets, brokenLoader, "test"));
        assertEquals(1, released);
        assertTrue(LeakyClientMod.CACHE_MAP.isEmpty());
        assertEquals(7, LeakyClientMod.primitiveField);
        assertEquals("constant", LeakyClientMod.FINAL_DIRECT);
    }

    @Test
    void levelUnloadGuardOnlyAcceptsClientSideLevels() {
        LevelAccessor serverLevel = fakeLevelAccessor(false);
        LevelAccessor clientLevel = fakeLevelAccessor(true);

        assertFalse(StaleClientReferences.isClientLevel(null));
        assertFalse(StaleClientReferences.isClientLevel(serverLevel));
        assertTrue(StaleClientReferences.isClientLevel(clientLevel));

        assertDoesNotThrow(() -> StaleClientReferences.onLevelUnload(null));
        assertDoesNotThrow(() -> StaleClientReferences.onLevelUnload(new LevelEvent.Unload(serverLevel)));
        assertDoesNotThrow(() -> StaleClientReferences.onLevelUnload(new LevelEvent.Unload(clientLevel)));
        assertDoesNotThrow(() -> StaleClientReferences.onLoggingOut(null));
    }

    @Test
    void registersOnEventBusAndGuardsServerSideLevelUnload() {
        IEventBus bus = BusBuilder.builder().build();
        AtomicInteger logoutCount = new AtomicInteger();
        AtomicInteger clientUnloadCount = new AtomicInteger();
        assertDoesNotThrow(() -> StaleClientReferences.register(null));
        assertDoesNotThrow(() -> StaleClientReferences.register(bus, logoutCount::incrementAndGet,
                clientUnloadCount::incrementAndGet));

        bus.post(new LevelEvent.Unload(fakeLevelAccessor(false)));
        assertEquals(0, clientUnloadCount.get(), "Server-side LevelEvent.Unload must not run client cleanup");

        bus.post(new LevelEvent.Unload(fakeLevelAccessor(true)));
        assertEquals(1, clientUnloadCount.get(), "Client-side LevelEvent.Unload must run client cleanup");
        assertEquals(0, logoutCount.get());

        bus.post(new ClientPlayerNetworkEvent.LoggingOut(null, null, null));
        assertEquals(1, logoutCount.get(), "ClientPlayerNetworkEvent.LoggingOut must run client cleanup");
        assertEquals(1, clientUnloadCount.get());

        // Real registration path also handles events safely without throwing.
        IEventBus liveBus = BusBuilder.builder().build();
        assertDoesNotThrow(() -> StaleClientReferences.register(liveBus));
        assertDoesNotThrow(() -> liveBus.post(new LevelEvent.Unload(fakeLevelAccessor(false))));
        assertDoesNotThrow(() -> liveBus.post(new LevelEvent.Unload(fakeLevelAccessor(true))));
        assertDoesNotThrow(() -> liveBus.post(new ClientPlayerNetworkEvent.LoggingOut(null, null, null)));
    }

    @Test
    void excludesVeilRegistryAccessAndKairaVkTargets() {
        assertFalse(StaleClientReferences.TARGETS.isEmpty());
        for (Target target : StaleClientReferences.TARGETS) {
            String fqcn = target.className();
            assertFalse(fqcn.startsWith("foundry.veil."),
                    "Wave 6 safety rule: must not clear Veil on LoggingOut/Unload: " + target);
            assertFalse(fqcn.contains("QuasarParticles") || fqcn.contains("FlareManager"),
                    "Wave 6 safety rule: must not clear Veil registryAccess: " + target);
            assertFalse(fqcn.contains("kaira") || fqcn.contains("Kaira"),
                    "Must skip KairaVK completely: " + target);
            assertFalse(fqcn.contains(".mixin."),
                    "Must target runtime class, never @Mixin class directly: " + target);
        }
        assertEquals(Collections.emptyList(),
                StaleClientReferences.TARGETS.stream()
                        .filter(t -> t.className().contains("cliente.cohete"))
                        .toList(),
                "EfectosCohete lives in cliente.plataforma, not cliente.cohete");
    }

    private static LevelAccessor fakeLevelAccessor(boolean clientSide) {
        return (LevelAccessor) Proxy.newProxyInstance(
                LevelAccessor.class.getClassLoader(),
                new Class<?>[] { LevelAccessor.class },
                (proxy, method, args) -> {
                    if ("isClientSide".equals(method.getName()) && method.getParameterCount() == 0) {
                        return clientSide;
                    }
                    if ("toString".equals(method.getName())) {
                        return "FakeLevelAccessor(clientSide=" + clientSide + ")";
                    }
                    if ("hashCode".equals(method.getName())) {
                        return System.identityHashCode(proxy);
                    }
                    if ("equals".equals(method.getName())) {
                        return proxy == args[0];
                    }
                    throw new UnsupportedOperationException(method.getName());
                });
    }
}
