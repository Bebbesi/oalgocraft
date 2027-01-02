package com.oalgocraft.mind.perception;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import com.oalgocraft.mind.api.AudioEvent;
import com.oalgocraft.mind.api.MindContext;
import com.oalgocraft.mind.api.MindEvent;
import com.oalgocraft.mind.api.UiSnapshot;
import com.oalgocraft.mind.bridge.EventBusStream;
import java.util.List;
import java.util.Locale;
import java.util.Random;
import java.util.concurrent.atomic.AtomicInteger;
import net.minecraft.network.chat.Component;
import net.minecraft.world.inventory.ContainerData;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Assertions;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;

/**
 * Unit tests verifying Wave 14 Track 7 reflection caching ({@link ClassValue} + {@link java.lang.invoke.MethodHandle})
 * and dirty-checked telemetry snapshot optimizations across:
 * {@link PlayerTelemetryCollector}, {@link UiIntrospector}, {@link ModUiAdapters},
 * {@link AudioSenseEngine}, and {@link ChatToastListener}.
 */
class UiTelemetryOptTest {

    @BeforeEach
    void setUp() {
        MindContext.get().resetForTests();
    }

    @AfterEach
    void tearDown() {
        MindContext.get().resetForTests();
    }

    // -------------------------------------------------------------------------
    // 1. ModUiAdapters: ClassValue + MethodHandle caching & live state parity
    // -------------------------------------------------------------------------

    static class BaseFakeMachine {
        @SuppressWarnings("unused")
        private int energy = 1200;
        @SuppressWarnings("unused")
        private double heat = 350.5;
        @SuppressWarnings("unused")
        private static final int STATIC_ENERGY = 99999;
        @SuppressWarnings("unused")
        private transient int transientProgress = 77;
        final AtomicInteger unsafeInvocations = new AtomicInteger();

        @SuppressWarnings("unused")
        public int extractEnergy() {
            return unsafeInvocations.incrementAndGet();
        }

        @SuppressWarnings("unused")
        public Object getOrCreateBuffer() {
            unsafeInvocations.incrementAndGet();
            return "bad";
        }
    }

    static final class SubFakeMachine extends BaseFakeMachine {
        @SuppressWarnings("unused")
        private int progress = 42;
        @SuppressWarnings("unused")
        private final double nanTemp = Double.NaN;
        @SuppressWarnings("unused")
        private final NestedGauge fluidTank = new NestedGauge(4000, 16000);
        @SuppressWarnings("unused")
        private final ContainerData syncData = new ContainerData() {
            private final int[] vals = {10, 20, 30};

            @Override
            public int get(int index) {
                return vals[index];
            }

            @Override
            public void set(int index, int value) {
                vals[index] = value;
            }

            @Override
            public int getCount() {
                return vals.length;
            }
        };

        void setProgress(int p) {
            this.progress = p;
        }
    }

    static final class NestedGauge {
        private int amount;
        private final int capacity;

        NestedGauge(int amount, int capacity) {
            this.amount = amount;
            this.capacity = capacity;
        }

        public int getAmount() {
            return amount;
        }

        public int getCapacity() {
            return capacity;
        }

        void setAmount(int amount) {
            this.amount = amount;
        }
    }

    @Test
    void modUiAdaptersCachesClassMetaAndReadsLiveStateViaMethodHandles() {
        ModUiAdapters adapters = new ModUiAdapters(MindContext.get());
        SubFakeMachine machine = new SubFakeMachine();

        JsonObject first = adapters.inspectObjects(null, null, machine);
        Assertions.assertTrue(first.has("generic"));
        JsonObject generic1 = first.getAsJsonObject("generic");
        JsonObject fields1 = generic1.getAsJsonObject("fields");
        Assertions.assertEquals(1200, fields1.get("be.energy").getAsInt());
        Assertions.assertEquals(350.5, fields1.get("be.heat").getAsDouble(), 1e-6);
        Assertions.assertEquals(42, fields1.get("be.progress").getAsInt());
        Assertions.assertFalse(fields1.has("be.STATIC_ENERGY"), "static fields must be excluded");
        Assertions.assertFalse(fields1.has("be.transientProgress"), "transient fields must be excluded");
        Assertions.assertFalse(fields1.has("be.nanTemp"), "NaN values must be skipped");

        JsonObject tank1 = fields1.getAsJsonObject("be.fluidTank");
        Assertions.assertEquals(4000, tank1.get("amount").getAsInt());
        Assertions.assertEquals(16000, tank1.get("capacity").getAsInt());

        JsonArray syncArr = generic1.getAsJsonObject("containerData").getAsJsonArray("syncData");
        Assertions.assertEquals(3, syncArr.size());
        Assertions.assertEquals(20, syncArr.get(1).getAsInt());
        Assertions.assertEquals(0, machine.unsafeInvocations.get(), "mutating methods must never be invoked");

        int cachedPlansAfterFirst = ModUiAdapters.cachedMemberPlanCountForTest(NestedGauge.class);
        Assertions.assertTrue(cachedPlansAfterFirst > 0, "NestedGauge member plans should be cached");

        // Mutate live state and re-inspect: MethodHandle cache must reflect updated values immediately.
        machine.setProgress(88);
        machine.fluidTank.setAmount(9500);
        JsonObject second = adapters.inspectObjects(null, null, machine);
        JsonObject fields2 = second.getAsJsonObject("generic").getAsJsonObject("fields");
        Assertions.assertEquals(88, fields2.get("be.progress").getAsInt());
        Assertions.assertEquals(9500, fields2.getAsJsonObject("be.fluidTank").get("amount").getAsInt());
        Assertions.assertEquals(cachedPlansAfterFirst,
                ModUiAdapters.cachedMemberPlanCountForTest(NestedGauge.class),
                "Repeated inspection must reuse cached member plans without unbounded growth");
        Assertions.assertEquals(0, machine.unsafeInvocations.get());
    }

    // -------------------------------------------------------------------------
    // 2. UiIntrospector: ClassValue CustomProbe + MethodHandle + summary cache
    // -------------------------------------------------------------------------

    static class CustomToggleWidget {
        @SuppressWarnings("unused")
        private int x = 15;
        @SuppressWarnings("unused")
        private int y = 25;
        @SuppressWarnings("unused")
        private int width = 80;
        @SuppressWarnings("unused")
        private int height = 20;
        @SuppressWarnings("unused")
        private boolean visible = true;
        @SuppressWarnings("unused")
        private boolean selected = false;
        @SuppressWarnings("unused")
        private String message = "FieldFallback";
        @SuppressWarnings("unused")
        private final List<String> tooltipLines = List.of("Toggle auto-eject", "Line 2");

        public String getMessage() {
            return "MethodWins";
        }

        void setSelected(boolean s) {
            this.selected = s;
        }

        void setVisible(boolean v) {
            this.visible = v;
        }
    }

    static final class InertObject {
        @SuppressWarnings("unused")
        private final int unrelated = 123;
    }

    @Test
    void uiIntrospectorCustomProbeUsesMethodHandlesAndCachesSummary() {
        CustomToggleWidget widget = new CustomToggleWidget();
        JsonObject json1 = UiIntrospector.inspectCustomWidgetForTest(widget, 0, 1, "children", true, false);
        Assertions.assertNotNull(json1);
        Assertions.assertEquals("custom_checkbox", json1.get("kind").getAsString());
        Assertions.assertEquals(15, json1.get("x").getAsInt());
        Assertions.assertEquals(55, json1.get("centerX").getAsInt());
        Assertions.assertEquals(35, json1.get("centerY").getAsInt());
        Assertions.assertEquals("MethodWins", json1.get("message").getAsString(),
                "Zero-arg getter method must take precedence over field");
        Assertions.assertFalse(json1.get("selected").getAsBoolean());
        Assertions.assertEquals(2, json1.getAsJsonArray("tooltip").size());

        // Live mutation must reflect immediately via cached MethodHandle
        widget.setSelected(true);
        JsonObject json2 = UiIntrospector.inspectCustomWidgetForTest(widget, 0, 1, "children", false, false);
        Assertions.assertNotNull(json2);
        Assertions.assertTrue(json2.get("selected").getAsBoolean());
        Assertions.assertFalse(json2.has("tooltip"));

        // Hidden filtering
        widget.setVisible(false);
        Assertions.assertNull(UiIntrospector.inspectCustomWidgetForTest(widget, 0, 1, "children", false, false));
        JsonObject hiddenShown = UiIntrospector.inspectCustomWidgetForTest(widget, 0, 1, "children", false, true);
        Assertions.assertNotNull(hiddenShown);
        Assertions.assertFalse(hiddenShown.get("visible").getAsBoolean());

        // Inert object returns null
        Assertions.assertNull(UiIntrospector.inspectCustomWidgetForTest(new InertObject(), 0, 0, "children", false, true));

        // Dirty-checked summary caching & flag formatting parity
        UiIntrospector introspector = new UiIntrospector();
        JsonObject w = new JsonObject();
        w.addProperty("index", 0);
        w.addProperty("kind", "button");
        w.addProperty("message", "Line1\nLine2");
        w.addProperty("x", 10);
        w.addProperty("y", 20);
        w.addProperty("width", 40);
        w.addProperty("height", 16);
        w.addProperty("active", false);
        w.addProperty("visible", false);
        w.addProperty("focused", true);
        w.addProperty("hovered", true);
        w.addProperty("custom", true);

        UiSnapshot snapA = new UiSnapshot(
                true, "com.example.TestScreen", "Title", 800, 600,
                false, -1, "", 0, 0, 0, 0,
                new JsonObject(), List.of(w), List.of(), new JsonObject()
        );
        String s1 = introspector.formatSummaryCached(snapA, false);
        Assertions.assertTrue(s1.contains("\"Line1 Line2\""));
        Assertions.assertTrue(s1.contains("[disabled,hidden,focused,hovered,custom]"));
        Assertions.assertEquals(0L, introspector.summaryCacheHitsForTests());

        String s2 = introspector.formatSummaryCached(snapA, false);
        Assertions.assertSame(s1, s2, "Unchanged snapshot must hit cached summary string");
        Assertions.assertEquals(1L, introspector.summaryCacheHitsForTests());

        // Different includeEmpty or different snapshot invalidates cache
        String s3 = introspector.formatSummaryCached(snapA, true);
        Assertions.assertEquals(s1, s3);
        Assertions.assertEquals(1L, introspector.summaryCacheHitsForTests());

        UiSnapshot snapB = new UiSnapshot(
                true, "com.example.TestScreen", "Updated Title", 800, 600,
                false, -1, "", 0, 0, 0, 0,
                new JsonObject(), List.of(w), List.of(), new JsonObject()
        );
        String s4 = introspector.formatSummaryCached(snapB, true);
        Assertions.assertTrue(s4.contains("Updated Title"));
        Assertions.assertEquals(1L, introspector.summaryCacheHitsForTests());
    }

    // -------------------------------------------------------------------------
    // 3. PlayerTelemetryCollector: dirty-checked cache, formatCoords, ClassValue TAN
    // -------------------------------------------------------------------------

    static final class FullThirstMock {
        int level = 18;
        float hydration = 4.25f;
        float exhaustion = 1.756f;

        public int getThirst() {
            return level;
        }

        public float getHydration() {
            return hydration;
        }

        public float getExhaustion() {
            return exhaustion;
        }
    }

    static final class PartialThirstMock {
        public int getThirst() {
            return 12;
        }
    }

    static final class EmptyThirstMock {
    }

    @Test
    void playerTelemetryDirtyCacheCoordsParityAndClassValueThirstProbes() {
        // DirtySnapshotCache hit/miss/defensive-copy/invalidation behavior
        PlayerTelemetryCollector.DirtySnapshotCache<String> cache =
                new PlayerTelemetryCollector.DirtySnapshotCache<>();
        AtomicInteger builds = new AtomicInteger();

        JsonObject r1 = cache.getOrCompute("state-1", () -> {
            builds.incrementAndGet();
            JsonObject o = new JsonObject();
            o.addProperty("health", 20.0);
            return o;
        });
        Assertions.assertEquals(1, builds.get());
        Assertions.assertEquals(0L, cache.hits());
        Assertions.assertEquals(1L, cache.misses());
        Assertions.assertEquals(1L, cache.revision());

        // Mutate caller copy and verify cache integrity
        r1.addProperty("health", -999.0);
        JsonObject r2 = cache.getOrCompute("state-1", () -> {
            builds.incrementAndGet();
            return new JsonObject();
        });
        Assertions.assertEquals(1, builds.get(), "Unchanged key must not invoke builder");
        Assertions.assertEquals(1L, cache.hits());
        Assertions.assertEquals(20.0, r2.get("health").getAsDouble(), 1e-6);

        // Changed key recomputes
        JsonObject r3 = cache.getOrCompute("state-2", () -> {
            builds.incrementAndGet();
            JsonObject o = new JsonObject();
            o.addProperty("health", 14.5);
            return o;
        });
        Assertions.assertEquals(2, builds.get());
        Assertions.assertEquals(2L, cache.misses());
        Assertions.assertEquals(2L, cache.revision());
        Assertions.assertEquals(14.5, r3.get("health").getAsDouble(), 1e-6);

        // Invalidate forces recomputation even for same key
        cache.invalidate();
        cache.getOrCompute("state-2", () -> {
            builds.incrementAndGet();
            JsonObject o = new JsonObject();
            o.addProperty("health", 14.5);
            return o;
        });
        Assertions.assertEquals(3, builds.get());

        // Bit-for-bit formatCoords parity against String.format(Locale.ROOT, "%.1f,%.1f,%.1f", ...)
        double[] edgeValues = {
                0.0, -0.0, -0.04, -0.05, -0.06, 0.04, 0.05, 0.06,
                0.15, 0.25, 0.35, 0.45, 0.55, 0.65, 0.75, 0.85, 0.95,
                -0.15, -0.25, -249.5, -60.0, -224.5, 123456.789, -9876543.21,
                1e14, -1e15, Double.NaN, Double.POSITIVE_INFINITY, Double.NEGATIVE_INFINITY
        };
        for (double x : edgeValues) {
            for (double y : new double[]{0.0, -0.05, 64.15, Double.NaN}) {
                double z = -x;
                String expected = String.format(Locale.ROOT, "%.1f,%.1f,%.1f",
                        Double.isFinite(x) ? x : 0.0,
                        Double.isFinite(y) ? y : 0.0,
                        Double.isFinite(z) ? z : 0.0);
                Assertions.assertEquals(expected, PlayerTelemetryCollector.formatCoords(x, y, z),
                        "Mismatch for (" + x + ", " + y + ", " + z + ")");
            }
        }
        Random rng = new Random(42L);
        for (int i = 0; i < 500; i++) {
            double x = (rng.nextDouble() - 0.5) * 100_000.0;
            double y = (rng.nextDouble() - 0.5) * 512.0;
            double z = (rng.nextDouble() - 0.5) * 100_000.0;
            String expected = String.format(Locale.ROOT, "%.1f,%.1f,%.1f", x, y, z);
            Assertions.assertEquals(expected, PlayerTelemetryCollector.formatCoords(x, y, z));
        }

        // round() table parity
        Assertions.assertEquals(12.35, PlayerTelemetryCollector.round(12.346, 2), 1e-9);
        Assertions.assertEquals(12.0, PlayerTelemetryCollector.round(12.346, 0), 1e-9);
        Assertions.assertEquals(0.0, PlayerTelemetryCollector.round(Double.NaN, 2), 1e-9);

        // ClassValue<ThirstHandles> handles multiple distinct classes cleanly without collision
        FullThirstMock full = new FullThirstMock();
        JsonObject t1 = PlayerTelemetryCollector.probeThirstObjectForTests(full);
        Assertions.assertEquals(18, t1.get("thirst").getAsInt());
        Assertions.assertEquals(4.25, t1.get("hydration").getAsDouble(), 1e-6);
        Assertions.assertEquals(1.76, t1.get("exhaustion").getAsDouble(), 1e-6);

        full.level = 9;
        JsonObject t2 = PlayerTelemetryCollector.probeThirstObjectForTests(full);
        Assertions.assertEquals(9, t2.get("thirst").getAsInt());

        JsonObject partial = PlayerTelemetryCollector.probeThirstObjectForTests(new PartialThirstMock());
        Assertions.assertEquals(12, partial.get("thirst").getAsInt());
        Assertions.assertFalse(partial.has("hydration"));
        Assertions.assertFalse(partial.has("exhaustion"));

        JsonObject empty = PlayerTelemetryCollector.probeThirstObjectForTests(new EmptyThirstMock());
        Assertions.assertEquals(0, empty.size());
    }

    // -------------------------------------------------------------------------
    // 4. AudioSenseEngine: zero-alloc dedup, classify cache, dirty statsJson, reverse recent
    // -------------------------------------------------------------------------

    @Test
    void audioSenseEngineDirtyStatsCacheDedupAndReverseRecentParity() {
        AudioSenseEngine engine = new AudioSenseEngine(16, 50L);
        Assertions.assertNotNull(engine.recordSound(
                "minecraft:block.stone.step", "block", "", 1.2, 64.0, 2.8,
                0.8f, 1.0f, false, false, 0, 64, 0, 0f, 1000L));
        // Within 50ms window at same rounded coords -> deduplicated
        Assertions.assertNull(engine.recordSound(
                "minecraft:block.stone.step", "block", "", 1.3, 64.1, 2.7,
                0.8f, 1.0f, false, false, 0, 64, 0, 0f, 1020L));
        // After 50ms window at same rounded coords -> accepted (in-place DedupSlot update)
        Assertions.assertNotNull(engine.recordSound(
                "minecraft:block.stone.step", "block", "", 1.2, 64.0, 2.8,
                0.8f, 1.0f, false, false, 0, 64, 0, 0f, 1060L));
        // Different sound & category
        Assertions.assertNotNull(engine.recordSound(
                "tacz:rifle_fire", "players", "Gunshot", 5.0, 64.0, 0.0,
                1.0f, 1.0f, false, false, 0, 64, 0, 0f, 1070L));

        // Dirty-checked statsJson caching + defensive copy protection
        JsonObject st1 = engine.statsJson();
        Assertions.assertEquals(3L, st1.get("totalCaptured").getAsLong());
        Assertions.assertEquals(1L, st1.get("totalDeduplicated").getAsLong());
        Assertions.assertEquals(1L, st1.get("totalAlerts").getAsLong());
        Assertions.assertEquals(0L, engine.statsCacheHitsForTests());

        st1.addProperty("totalCaptured", -1L);
        JsonObject st2 = engine.statsJson();
        Assertions.assertEquals(3L, st2.get("totalCaptured").getAsLong(),
                "Caller mutation must not corrupt cached stats snapshot");
        Assertions.assertEquals(1L, engine.statsCacheHitsForTests());

        // Another duplicate invalidates cached stats because totalDeduplicated changed
        Assertions.assertNull(engine.recordSound(
                "tacz:rifle_fire", "players", "Gunshot", 5.0, 64.0, 0.0,
                1.0f, 1.0f, false, false, 0, 64, 0, 0f, 1080L));
        JsonObject st3 = engine.statsJson();
        Assertions.assertEquals(2L, st3.get("totalDeduplicated").getAsLong());
        Assertions.assertEquals(1L, engine.statsCacheHitsForTests());

        // Reverse-scan recentEvents returns newest N in chronological order
        List<AudioEvent> newestTwo = engine.recentEvents(0L, 2, null, 0.0);
        Assertions.assertEquals(2, newestTwo.size());
        Assertions.assertEquals(1060L, newestTwo.get(0).timestampMs());
        Assertions.assertEquals(1070L, newestTwo.get(1).timestampMs());

        // Classification cache handles mixed case / whitespace and repeated lookups identically
        Assertions.assertEquals("DANGER", AudioSenseEngine.classifySound("  MINECRAFT:Entity.Creeper.Primed ", " HOSTILE ", ""));
        Assertions.assertEquals("DANGER", AudioSenseEngine.classifySound("  MINECRAFT:Entity.Creeper.Primed ", " HOSTILE ", ""));
        Assertions.assertEquals("GUNSHOT", AudioSenseEngine.classifySound("tacz:rifle_fire", "players", "Gunshot"));
        Assertions.assertEquals("GUNSHOT", AudioSenseEngine.classifySound("tacz:rifle_fire", "players", "Gunshot"));
    }

    // -------------------------------------------------------------------------
    // 5. ChatToastListener: ClassValue generic toast, dirty HUD cache, early-exit pagination
    // -------------------------------------------------------------------------

    static class BaseCustomToast {
        @SuppressWarnings("unused")
        private Component header = Component.literal("Base Header");
        @SuppressWarnings("unused")
        private static final String STATIC_TITLE = "IgnoredStatic";
        @SuppressWarnings("unused")
        private final int unrelatedCounter = 42;
    }

    static final class ModCustomToast extends BaseCustomToast {
        @SuppressWarnings("unused")
        private String title = "Quest Completed";
        @SuppressWarnings("unused")
        private String descriptionText = "Earned 1x Diamond";

        void setTitle(String t) {
            this.title = t;
        }
    }

    @Test
    void chatToastListenerGenericToastMethodHandlesHudCacheAndPagination() throws Exception {
        // ClassValue<GenericToastField[]> + MethodHandle live read
        ModCustomToast toast = new ModCustomToast();
        JsonObject t1 = new JsonObject();
        ChatToastListener.populateGenericToastObject(toast, t1);
        Assertions.assertEquals("Quest Completed", t1.get("title").getAsString());
        Assertions.assertEquals("Earned 1x Diamond", t1.get("descriptionText").getAsString());
        Assertions.assertEquals("Base Header", t1.get("header").getAsString());
        Assertions.assertFalse(t1.has("STATIC_TITLE"));
        Assertions.assertFalse(t1.has("unrelatedCounter"));

        toast.setTitle("Second Quest");
        JsonObject t2 = new JsonObject();
        ChatToastListener.populateGenericToastObject(toast, t2);
        Assertions.assertEquals("Second Quest", t2.get("title").getAsString());

        // EventBusStream publishOwned integration + pagination + search cache + dirty HUD cache
        MindContext ctx = MindContext.get();
        try (EventBusStream bus = new EventBusStream(64, 16, ctx)) {
            ChatToastListener listener = new ChatToastListener(64);
            listener.register();

            for (int i = 1; i <= 5; i++) {
                JsonObject d = new JsonObject();
                d.addProperty("message", "Hello message #" + i);
                listener.recordEntry("chat", "chat_player", "INFO", d);
            }
            JsonObject toastData = new JsonObject();
            toastData.addProperty("toastType", "advancement");
            toastData.addProperty("title", "Diamond Pickaxe");
            listener.recordEntry("toast", "toast_advancement", "INFO", toastData);

            // Verify EventBusStream received all 6 entries via publishOwned
            List<MindEvent> busEvents = bus.recent(0L, null, 20);
            Assertions.assertEquals(6, busEvents.size());

            // since == 0 backward pagination: newest 2 chat entries in chronological order + hasMore=true
            JsonObject pLatest = new JsonObject();
            pLatest.addProperty("limit", 2);
            JsonObject latest = ctx.getRpc("chat.recent").orElseThrow().handle(pLatest);
            Assertions.assertEquals(2, latest.get("count").getAsInt());
            Assertions.assertTrue(latest.get("hasMore").getAsBoolean());
            JsonArray arrLatest = latest.getAsJsonArray("entries");
            Assertions.assertEquals("Hello message #4", arrLatest.get(0).getAsJsonObject().get("message").getAsString());
            Assertions.assertEquals("Hello message #5", arrLatest.get(1).getAsJsonObject().get("message").getAsString());

            // since > 0 forward pagination: oldest 2 after seq 1 + hasMore=true
            JsonObject pForward = new JsonObject();
            pForward.addProperty("since", 1L);
            pForward.addProperty("limit", 2);
            JsonObject forward = ctx.getRpc("chat.recent").orElseThrow().handle(pForward);
            Assertions.assertEquals(2, forward.get("count").getAsInt());
            Assertions.assertTrue(forward.get("hasMore").getAsBoolean());
            JsonArray arrFwd = forward.getAsJsonArray("entries");
            Assertions.assertEquals("Hello message #2", arrFwd.get(0).getAsJsonObject().get("message").getAsString());
            Assertions.assertEquals("Hello message #3", arrFwd.get(1).getAsJsonObject().get("message").getAsString());
            Assertions.assertEquals(3L, forward.get("nextSince").getAsLong());

            // Exact limit match (remaining 2 after seq 3) -> hasMore=false
            JsonObject pExact = new JsonObject();
            pExact.addProperty("since", 3L);
            pExact.addProperty("limit", 2);
            JsonObject exact = ctx.getRpc("chat.recent").orElseThrow().handle(pExact);
            Assertions.assertEquals(2, exact.get("count").getAsInt());
            Assertions.assertFalse(exact.get("hasMore").getAsBoolean());

            // since >= lastSeq fast-path -> empty page, hasMore=false
            JsonObject pCaughtUp = new JsonObject();
            pCaughtUp.addProperty("since", listener.getLastSeq());
            JsonObject caughtUp = ctx.getRpc("chat.recent").orElseThrow().handle(pCaughtUp);
            Assertions.assertEquals(0, caughtUp.get("count").getAsInt());
            Assertions.assertFalse(caughtUp.get("hasMore").getAsBoolean());

            // Repeated search hits lazy cached search blob
            JsonObject pSearch = new JsonObject();
            pSearch.addProperty("search", "MESSAGE #3");
            JsonObject sRes1 = ctx.getRpc("chat.recent").orElseThrow().handle(pSearch);
            JsonObject sRes2 = ctx.getRpc("chat.recent").orElseThrow().handle(pSearch);
            Assertions.assertEquals(1, sRes1.get("count").getAsInt());
            Assertions.assertEquals(1, sRes2.get("count").getAsInt());

            // Toast filter
            JsonObject pToast = new JsonObject();
            pToast.addProperty("type", "ADVANCEMENT");
            JsonObject toastRes = ctx.getRpc("toasts.recent").orElseThrow().handle(pToast);
            Assertions.assertEquals(1, toastRes.get("count").getAsInt());

            // Dirty-checked active HUD cache in hud.messages
            JsonObject hud1 = ctx.getRpc("hud.messages").orElseThrow().handle(new JsonObject());
            Assertions.assertEquals(0L, listener.hudActiveCacheHitsForTests());
            hud1.getAsJsonObject("active").addProperty("title", "MUTATED");

            JsonObject hud2 = ctx.getRpc("hud.messages").orElseThrow().handle(new JsonObject());
            Assertions.assertEquals(1L, listener.hudActiveCacheHitsForTests());
            Assertions.assertEquals("", hud2.getAsJsonObject("active").get("title").getAsString(),
                    "Caller mutation must not corrupt cached active HUD JSON");
        }
    }
}
