package com.oalgocraft.mind.perception;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import com.oalgocraft.mind.api.JsonUtil;
import com.oalgocraft.mind.api.MindContext;
import com.oalgocraft.mind.bridge.EventBusStream;
import java.lang.invoke.MethodHandle;
import java.lang.invoke.MethodHandles;
import java.lang.invoke.MethodType;
import java.lang.reflect.Field;
import java.lang.reflect.Modifier;
import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.Collections;
import java.util.Deque;
import java.util.IdentityHashMap;
import java.util.Iterator;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.UUID;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicLong;
import net.minecraft.advancements.AdvancementHolder;
import net.minecraft.advancements.DisplayInfo;
import net.minecraft.client.Minecraft;
import net.minecraft.client.gui.Hud;
import net.minecraft.client.gui.components.toasts.AdvancementToast;
import net.minecraft.client.gui.components.toasts.RecipeToast;
import net.minecraft.client.gui.components.toasts.SystemToast;
import net.minecraft.client.gui.components.toasts.Toast;
import net.minecraft.client.gui.components.toasts.TutorialToast;
import net.minecraft.client.multiplayer.ClientPacketListener;
import net.minecraft.client.multiplayer.ServerData;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.network.chat.ChatType;
import net.minecraft.network.chat.Component;
import net.minecraft.util.FormattedCharSequence;
import net.minecraft.world.item.ItemStack;
import net.neoforged.bus.api.SubscribeEvent;
import net.neoforged.neoforge.client.event.ClientChatEvent;
import net.neoforged.neoforge.client.event.ClientChatReceivedEvent;
import net.neoforged.neoforge.client.event.ClientPlayerNetworkEvent;
import net.neoforged.neoforge.client.event.ClientTickEvent;
import net.neoforged.neoforge.client.event.ToastAddEvent;
import net.neoforged.neoforge.common.NeoForge;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * Real-time capture for incoming/outgoing chat, system messages, toasts (advancements, recipes,
 * system, tutorial, modded), session login/logout events, and HUD title/subtitle/actionbar text.
 *
 * <p>MC 26.4 field names on {@link Hud} and toast classes were verified against bytecode via javap.
 */
public final class ChatToastListener {
    private static final Logger LOG = LoggerFactory.getLogger("oalgomind.chat");
    public static final int DEFAULT_CAPACITY = 2_000;
    public static final int TOAST_BUFFER_CAPACITY = 500;
    public static final int HUD_BUFFER_CAPACITY = 500;
    public static final int DEFAULT_CHAT_LIMIT = 100;
    public static final int DEFAULT_SUB_LIMIT = 50;
    public static final int MAX_VANILLA_CHAT_LEN = 256;
    public static final int MAX_COMMAND_LEN = 32_767;

    private static final Set<String> WARN_SYSTEM_TOAST_IDS = Set.of(
            "PACK_LOAD_FAILURE",
            "WORLD_ACCESS_FAILURE",
            "PACK_COPY_FAILURE",
            "FILE_DROP_FAILURE",
            "LOW_DISK_SPACE",
            "CHUNK_LOAD_FAILURE",
            "CHUNK_SAVE_FAILURE",
            "UNSECURE_SERVER_WARNING"
    );

    private static volatile ChatToastListener instance;

    private final Object lock = new Object();
    private final int capacity;
    private final Deque<StreamEntry> ringBuffer;
    private final Deque<StreamEntry> toastBuffer;
    private final Deque<StreamEntry> hudBuffer;
    private final AtomicLong seqGen = new AtomicLong(0L);
    private volatile boolean attached;

    // Last observed HUD state (updated on MC client thread, read safely from RPC thread).
    private volatile String activeTitle = "";
    private volatile String activeSubtitle = "";
    private volatile int activeTitleTime;
    private volatile int activeFadeIn;
    private volatile int activeStay;
    private volatile int activeFadeOut;
    private volatile String activeActionbar = "";
    private volatile int activeActionbarTime;
    private volatile boolean activeAnimateOverlay;

    // Deduplication state (client thread only).
    private Component lastTitleComp;
    private Component lastSubtitleComp;
    private Component lastOverlayComp;
    private String lastEmittedTitle = "";
    private String lastEmittedSubtitle = "";
    private int lastObservedTitleTime;
    private String lastEmittedActionbar = "";
    private boolean hudFadeDefaultsSynced;

    // Dirty-checked active HUD JSON cache (bumped only when active HUD fields change).
    private final AtomicLong hudStateVersion = new AtomicLong(1L);
    private final AtomicLong hudActiveCacheHits = new AtomicLong(0L);
    private volatile CachedActiveHud cachedActiveHud;
    private volatile Boolean cachedHudReflectionOk;

    private record CachedActiveHud(long version, JsonObject json) {
    }

    private record RecipeEntryHandles(MethodHandle unlockedItem, MethodHandle categoryItem) {
        static final RecipeEntryHandles MISSING = new RecipeEntryHandles(null, null);
    }

    private record GenericToastField(String name, MethodHandle getter, Field fallbackField) {
        Object read(Object instance) throws Throwable {
            if (getter != null) {
                return getter.invokeExact(instance);
            }
            return fallbackField != null ? fallbackField.get(instance) : null;
        }
    }

    private static final ClassValue<RecipeEntryHandles> RECIPE_ENTRY_HANDLES_CACHE = new ClassValue<>() {
        @Override
        protected RecipeEntryHandles computeValue(Class<?> cls) {
            MethodHandles.Lookup lookup = MethodHandles.lookup();
            MethodHandle unlocked = unreflectNoArg(lookup, cls, "unlockedItem");
            MethodHandle category = unreflectNoArg(lookup, cls, "categoryItem");
            if (unlocked == null && category == null) {
                return RecipeEntryHandles.MISSING;
            }
            return new RecipeEntryHandles(unlocked, category);
        }
    };

    private static final ClassValue<GenericToastField[]> GENERIC_TOAST_FIELDS_CACHE = new ClassValue<>() {
        @Override
        protected GenericToastField[] computeValue(Class<?> toastClass) {
            MethodHandles.Lookup lookup = MethodHandles.lookup();
            List<GenericToastField> fields = new ArrayList<>();
            Class<?> cls = toastClass;
            int depth = 0;
            while (cls != null && cls != Object.class && depth++ < 3) {
                for (Field f : cls.getDeclaredFields()) {
                    if (Modifier.isStatic(f.getModifiers())) {
                        continue;
                    }
                    String lower = f.getName().toLowerCase(Locale.ROOT);
                    if (!lower.contains("title") && !lower.contains("header")
                            && !lower.contains("message") && !lower.contains("desc")
                            && !lower.contains("text") && !lower.contains("line")) {
                        continue;
                    }
                    try {
                        f.setAccessible(true);
                        MethodHandle getter = null;
                        try {
                            getter = lookup.unreflectGetter(f)
                                    .asType(MethodType.methodType(Object.class, Object.class));
                        } catch (Throwable ignored) {
                        }
                        fields.add(new GenericToastField(f.getName(), getter, f));
                    } catch (Throwable ignored) {
                    }
                }
                cls = cls.getSuperclass();
            }
            return fields.toArray(new GenericToastField[0]);
        }
    };

    private static final class StreamEntry {
        private final long seq;
        private final long timestampMs;
        private final String topic;
        private final String kind;
        private final String kindLower;
        private final String severity;
        private final JsonObject data;
        private volatile String cachedSearchTextLower;

        StreamEntry(long seq, long timestampMs, String topic, String kind, String severity, JsonObject data) {
            this.seq = seq;
            this.timestampMs = timestampMs;
            this.topic = topic;
            this.kind = kind;
            this.kindLower = kind != null ? kind.toLowerCase(Locale.ROOT) : "";
            this.severity = severity;
            this.data = data;
        }

        long seq() {
            return seq;
        }

        String topic() {
            return topic;
        }

        String kind() {
            return kind;
        }

        JsonObject data() {
            return data;
        }

        boolean matchesSearch(String needle) {
            if (kindLower.contains(needle)) {
                return true;
            }
            String blob = cachedSearchTextLower;
            if (blob == null) {
                blob = data.toString().toLowerCase(Locale.ROOT);
                cachedSearchTextLower = blob;
            }
            return blob.contains(needle);
        }

        JsonObject toJson() {
            JsonObject out = data.deepCopy();
            out.addProperty("seq", seq);
            out.addProperty("ts", timestampMs);
            out.addProperty("topic", topic);
            out.addProperty("kind", kind);
            out.addProperty("severity", severity);
            return out;
        }
    }

    /** Lazy holder for MC 26.4 MethodHandle reflection caches so unit tests never load Minecraft classes. */
    private static final class ReflectionCache {
        static final MethodHandle HUD_TITLE = findFieldGetter(Hud.class, "title", Object.class);
        static final MethodHandle HUD_SUBTITLE = findFieldGetter(Hud.class, "subtitle", Object.class);
        static final MethodHandle HUD_TITLE_TIME = findFieldGetter(Hud.class, "titleTime", int.class);
        static final MethodHandle HUD_TITLE_FADE_IN = findFieldGetter(Hud.class, "titleFadeInTime", int.class);
        static final MethodHandle HUD_TITLE_STAY = findFieldGetter(Hud.class, "titleStayTime", int.class);
        static final MethodHandle HUD_TITLE_FADE_OUT = findFieldGetter(Hud.class, "titleFadeOutTime", int.class);
        static final MethodHandle HUD_OVERLAY_MSG = findFieldGetter(Hud.class, "overlayMessageString", Object.class);
        static final MethodHandle HUD_OVERLAY_TIME = findFieldGetter(Hud.class, "overlayMessageTime", int.class);
        static final MethodHandle HUD_OVERLAY_ANIMATE = findFieldGetter(Hud.class, "animateOverlayMessageColor", boolean.class);
        static final boolean HUD_OK = HUD_TITLE != null && HUD_SUBTITLE != null
                && HUD_TITLE_TIME != null && HUD_OVERLAY_MSG != null && HUD_OVERLAY_TIME != null;

        static final MethodHandle ADV_HOLDER = findFieldGetter(AdvancementToast.class, "advancement", Object.class);
        static final MethodHandle ADV_ICON = findFieldGetter(AdvancementToast.class, "iconItem", Object.class);
        static final MethodHandle RECIPE_ITEMS = findFieldGetter(RecipeToast.class, "recipeItems", Object.class);
        static final MethodHandle SYS_ID = findFieldGetter(SystemToast.class, "id", Object.class);
        static final MethodHandle SYS_TITLE_LINES = findFieldGetter(SystemToast.class, "titleLines", Object.class);
        static final MethodHandle SYS_MESSAGE_LINES = findFieldGetter(SystemToast.class, "messageLines", Object.class);
        static final MethodHandle TUT_ICON = findFieldGetter(TutorialToast.class, "icon", Object.class);
        static final MethodHandle TUT_LINES = findFieldGetter(TutorialToast.class, "lines", Object.class);
        static final MethodHandle TUT_PROGRESSABLE = findFieldGetter(TutorialToast.class, "progressable", boolean.class);
        static final MethodHandle TUT_PROGRESS = findFieldGetter(TutorialToast.class, "progress", float.class);

        static final Map<Object, String> SYSTEM_TOAST_ID_NAMES = buildSystemToastIdMap();

        private static MethodHandle findFieldGetter(Class<?> owner, String name, Class<?> returnType) {
            try {
                Field f = owner.getDeclaredField(name);
                f.setAccessible(true);
                return MethodHandles.lookup().unreflectGetter(f)
                        .asType(MethodType.methodType(returnType, owner));
            } catch (Throwable t) {
                LOG.warn("[oalgomind] Reflection field missing: {}.{} ({})", owner.getSimpleName(), name, t.toString());
                return null;
            }
        }

        private static Map<Object, String> buildSystemToastIdMap() {
            Map<Object, String> map = new IdentityHashMap<>();
            try {
                for (Field f : SystemToast.SystemToastId.class.getDeclaredFields()) {
                    int mod = f.getModifiers();
                    if (Modifier.isStatic(mod) && f.getType() == SystemToast.SystemToastId.class) {
                        f.setAccessible(true);
                        Object v = f.get(null);
                        if (v != null) {
                            map.put(v, f.getName());
                        }
                    }
                }
            } catch (Throwable ignored) {
            }
            return map;
        }
    }

    public ChatToastListener() {
        this(DEFAULT_CAPACITY);
    }

    public ChatToastListener(int capacity) {
        if (capacity <= 0) {
            throw new IllegalArgumentException("capacity must be > 0, got " + capacity);
        }
        this.capacity = capacity;
        this.ringBuffer = new ArrayDeque<>(Math.min(capacity, 512));
        this.toastBuffer = new ArrayDeque<>(Math.min(TOAST_BUFFER_CAPACITY, 128));
        this.hudBuffer = new ArrayDeque<>(Math.min(HUD_BUFFER_CAPACITY, 128));
    }

    public static synchronized ChatToastListener install() {
        return install(DEFAULT_CAPACITY);
    }

    public static synchronized ChatToastListener install(int capacity) {
        ChatToastListener current = instance;
        if (current == null || (capacity > 0 && current.capacity != capacity)) {
            if (current != null) {
                current.detach();
                current.clear();
            }
            current = new ChatToastListener(capacity > 0 ? capacity : DEFAULT_CAPACITY);
            instance = current;
        }
        current.register();
        current.attach();
        return current;
    }

    public static synchronized void uninstall() {
        ChatToastListener current = instance;
        if (current != null) {
            current.detach();
            current.clear();
        }
    }

    public static ChatToastListener getInstance() {
        return instance;
    }

    public void register() {
        MindContext ctx = MindContext.get();
        ctx.registerService(ChatToastListener.class, this);
        ctx.registerRpc("chat.recent", this::rpcChatRecent);
        ctx.registerRpc("chat.send", this::rpcChatSend);
        ctx.registerRpc("chat.clear", this::rpcChatClear);
        ctx.registerRpc("toasts.recent", this::rpcToastsRecent);
        ctx.registerRpc("hud.messages", this::rpcHudMessages);
    }

    public synchronized void attach() {
        if (attached) {
            return;
        }
        try {
            NeoForge.EVENT_BUS.register(this);
            attached = true;
        } catch (Throwable t) {
            LOG.warn("[oalgomind] Failed to register ChatToastListener on NeoForge.EVENT_BUS: {}", t.toString());
        }
    }

    public synchronized void detach() {
        if (!attached) {
            return;
        }
        attached = false;
        resetHudDedupe();
        try {
            NeoForge.EVENT_BUS.unregister(this);
        } catch (Throwable ignored) {
        }
    }

    public boolean isAttached() {
        return attached;
    }

    public int getCapacity() {
        return capacity;
    }

    public int size() {
        synchronized (lock) {
            return ringBuffer.size();
        }
    }

    public long getLastSeq() {
        return seqGen.get();
    }

    @SubscribeEvent
    public void onChatReceived(ClientChatReceivedEvent event) {
        if (event == null) {
            return;
        }
        try {
            Component comp = event.getMessage();
            String text = comp != null ? comp.getString() : "";
            boolean isSystem = event.isSystem();
            boolean isOverlay = (event instanceof ClientChatReceivedEvent.System sys) && sys.isOverlay();
            UUID sender = event.getSender();

            JsonObject data = new JsonObject();
            data.addProperty("direction", "incoming");
            data.addProperty("message", text);
            data.addProperty("isSystem", isSystem);
            data.addProperty("isOverlay", isOverlay);
            if (sender != null) {
                data.addProperty("senderUuid", sender.toString());
            }

            ChatType.Bound bound = event.getBoundChatType();
            if (bound != null) {
                String chatTypeName = bound.chatType() != null ? bound.chatType().getRegisteredName() : "unknown";
                data.addProperty("chatType", chatTypeName);
                if (bound.name() != null) {
                    data.addProperty("senderName", bound.name().getString());
                }
                bound.targetName().ifPresent(t -> data.addProperty("targetName", t.getString()));
            } else if (isSystem) {
                data.addProperty("chatType", isOverlay ? "system_overlay" : "system");
            }

            String kind = isSystem ? (isOverlay ? "chat_overlay" : "chat_system") : "chat_player";
            recordAndPublish("chat", kind, "INFO", data);
        } catch (Throwable t) {
            LOG.warn("[oalgomind] Error capturing ClientChatReceivedEvent: {}", t.toString());
        }
    }

    @SubscribeEvent
    public void onClientChat(ClientChatEvent event) {
        if (event == null) {
            return;
        }
        try {
            String msg = event.getMessage() != null ? event.getMessage() : "";
            String orig = event.getOriginalMessage() != null ? event.getOriginalMessage() : msg;
            boolean isCmd = msg.startsWith("/");

            JsonObject data = new JsonObject();
            data.addProperty("direction", "outgoing");
            data.addProperty("message", msg);
            if (!orig.equals(msg)) {
                data.addProperty("originalMessage", orig);
            }
            data.addProperty("isCommand", isCmd);
            data.addProperty("source", "client_chat_event");

            recordAndPublish("chat", isCmd ? "command_outgoing" : "chat_outgoing", "INFO", data);
        } catch (Throwable t) {
            LOG.warn("[oalgomind] Error capturing ClientChatEvent: {}", t.toString());
        }
    }

    @SubscribeEvent
    public void onToastAdd(ToastAddEvent event) {
        if (event == null || event.getToast() == null) {
            return;
        }
        try {
            Toast toast = event.getToast();
            JsonObject data = describeToast(toast);
            String severity = "INFO";
            String toastType = JsonUtil.getString(data, "toastType", "modded");
            String toastId = JsonUtil.getString(data, "toastId", "");
            if ("system".equals(toastType) && WARN_SYSTEM_TOAST_IDS.contains(toastId)) {
                severity = "WARN";
            }
            recordAndPublish("toast", "toast_" + toastType, severity, data);
        } catch (Throwable t) {
            LOG.warn("[oalgomind] Error capturing ToastAddEvent: {}", t.toString());
        }
    }

    @SubscribeEvent
    public void onLoggingIn(ClientPlayerNetworkEvent.LoggingIn event) {
        resetHudDedupe();
        try {
            JsonObject data = buildSessionData("login", event);
            recordAndPublish("session", "session_login", "INFO", data);
        } catch (Throwable t) {
            LOG.warn("[oalgomind] Error capturing LoggingIn: {}", t.toString());
        }
    }

    @SubscribeEvent
    public void onLoggingOut(ClientPlayerNetworkEvent.LoggingOut event) {
        resetHudDedupe();
        try {
            JsonObject data = buildSessionData("logout", event);
            recordAndPublish("session", "session_logout", "INFO", data);
        } catch (Throwable t) {
            LOG.warn("[oalgomind] Error capturing LoggingOut: {}", t.toString());
        }
    }

    @SubscribeEvent
    public void onClientTick(ClientTickEvent.Post event) {
        if (!ReflectionCache.HUD_OK) {
            return;
        }
        try {
            Minecraft mc = Minecraft.getInstance();
            if (mc == null || mc.gui == null || mc.gui.hud == null) {
                return;
            }
            pollHud(mc.gui.hud);
        } catch (Throwable ignored) {
        }
    }

    private void pollHud(Hud hud) throws Throwable {
        boolean hudDirty = false;
        int titleTime = (int) ReflectionCache.HUD_TITLE_TIME.invokeExact(hud);

        if (titleTime > 0 || lastObservedTitleTime != 0 || activeTitleTime != 0 || !hudFadeDefaultsSynced) {
            int clampedTitleTime = Math.max(0, titleTime);
            int fadeIn = ReflectionCache.HUD_TITLE_FADE_IN != null
                    ? (int) ReflectionCache.HUD_TITLE_FADE_IN.invokeExact(hud) : 0;
            int stay = ReflectionCache.HUD_TITLE_STAY != null
                    ? (int) ReflectionCache.HUD_TITLE_STAY.invokeExact(hud) : 0;
            int fadeOut = ReflectionCache.HUD_TITLE_FADE_OUT != null
                    ? (int) ReflectionCache.HUD_TITLE_FADE_OUT.invokeExact(hud) : 0;
            hudFadeDefaultsSynced = true;

            if (activeTitleTime != clampedTitleTime) {
                activeTitleTime = clampedTitleTime;
                hudDirty = true;
            }
            if (activeFadeIn != fadeIn) {
                activeFadeIn = fadeIn;
                hudDirty = true;
            }
            if (activeStay != stay) {
                activeStay = stay;
                hudDirty = true;
            }
            if (activeFadeOut != fadeOut) {
                activeFadeOut = fadeOut;
                hudDirty = true;
            }

            if (titleTime > 0) {
                Object titleRaw = ReflectionCache.HUD_TITLE.invokeExact(hud);
                Object subtitleRaw = ReflectionCache.HUD_SUBTITLE.invokeExact(hud);
                Component titleComp = titleRaw instanceof Component c ? c : null;
                Component subtitleComp = subtitleRaw instanceof Component c ? c : null;
                if (titleComp != null || subtitleComp != null) {
                    boolean compsUnchanged = titleComp == lastTitleComp && subtitleComp == lastSubtitleComp;
                    boolean retriggered = titleTime > lastObservedTitleTime;
                    if (!compsUnchanged || retriggered) {
                        String titleText = compsUnchanged ? lastEmittedTitle : (titleComp != null ? titleComp.getString() : "");
                        String subtitleText = compsUnchanged ? lastEmittedSubtitle : (subtitleComp != null ? subtitleComp.getString() : "");
                        lastTitleComp = titleComp;
                        lastSubtitleComp = subtitleComp;
                        if (!activeTitle.equals(titleText)) {
                            activeTitle = titleText;
                            hudDirty = true;
                        }
                        if (!activeSubtitle.equals(subtitleText)) {
                            activeSubtitle = subtitleText;
                            hudDirty = true;
                        }
                        if (!titleText.isEmpty() || !subtitleText.isEmpty()) {
                            boolean textChanged = !titleText.equals(lastEmittedTitle) || !subtitleText.equals(lastEmittedSubtitle);
                            if (textChanged || retriggered) {
                                JsonObject data = new JsonObject();
                                data.addProperty("title", titleText);
                                data.addProperty("subtitle", subtitleText);
                                data.addProperty("titleTime", titleTime);
                                data.addProperty("fadeIn", fadeIn);
                                data.addProperty("stay", stay);
                                data.addProperty("fadeOut", fadeOut);
                                recordAndPublish("title", titleText.isEmpty() ? "subtitle" : "title", "INFO", data);
                                lastEmittedTitle = titleText;
                                lastEmittedSubtitle = subtitleText;
                            }
                        } else {
                            lastEmittedTitle = "";
                            lastEmittedSubtitle = "";
                        }
                    }
                    lastObservedTitleTime = titleTime;
                } else {
                    hudDirty |= clearTitleState();
                }
            } else {
                hudDirty |= clearTitleState();
            }
        }

        int overlayTime = (int) ReflectionCache.HUD_OVERLAY_TIME.invokeExact(hud);
        if (overlayTime > 0 || activeActionbarTime != 0 || lastOverlayComp != null) {
            int clampedOverlayTime = Math.max(0, overlayTime);
            boolean animate = ReflectionCache.HUD_OVERLAY_ANIMATE != null
                    && (boolean) ReflectionCache.HUD_OVERLAY_ANIMATE.invokeExact(hud);
            if (activeActionbarTime != clampedOverlayTime) {
                activeActionbarTime = clampedOverlayTime;
                hudDirty = true;
            }
            if (activeAnimateOverlay != animate) {
                activeAnimateOverlay = animate;
                hudDirty = true;
            }

            if (overlayTime > 0) {
                Object overlayRaw = ReflectionCache.HUD_OVERLAY_MSG.invokeExact(hud);
                Component overlayComp = overlayRaw instanceof Component c ? c : null;
                if (overlayComp != null) {
                    if (overlayComp != lastOverlayComp) {
                        lastOverlayComp = overlayComp;
                        String overlayText = overlayComp.getString();
                        if (!activeActionbar.equals(overlayText)) {
                            activeActionbar = overlayText;
                            hudDirty = true;
                        }
                        if (!overlayText.isEmpty()) {
                            // Compare text only so mods that refresh identical actionbar text every tick do not spam.
                            if (!overlayText.equals(lastEmittedActionbar)) {
                                JsonObject data = new JsonObject();
                                data.addProperty("actionbar", overlayText);
                                data.addProperty("message", overlayText);
                                data.addProperty("overlayTime", overlayTime);
                                data.addProperty("animateColor", animate);
                                recordAndPublish("title", "actionbar", "INFO", data);
                                lastEmittedActionbar = overlayText;
                            }
                        } else {
                            lastEmittedActionbar = "";
                        }
                    }
                } else {
                    hudDirty |= clearOverlayState();
                }
            } else {
                hudDirty |= clearOverlayState();
            }
        }

        if (hudDirty) {
            hudStateVersion.incrementAndGet();
        }
    }

    private boolean clearTitleState() {
        boolean changed = !activeTitle.isEmpty() || !activeSubtitle.isEmpty();
        lastTitleComp = null;
        lastSubtitleComp = null;
        activeTitle = "";
        activeSubtitle = "";
        lastEmittedTitle = "";
        lastEmittedSubtitle = "";
        lastObservedTitleTime = 0;
        return changed;
    }

    private boolean clearOverlayState() {
        boolean changed = !activeActionbar.isEmpty();
        lastOverlayComp = null;
        activeActionbar = "";
        lastEmittedActionbar = "";
        return changed;
    }

    private void resetHudDedupe() {
        lastTitleComp = null;
        lastSubtitleComp = null;
        lastOverlayComp = null;
        lastEmittedTitle = "";
        lastEmittedSubtitle = "";
        lastObservedTitleTime = 0;
        lastEmittedActionbar = "";
        hudFadeDefaultsSynced = false;
        activeTitle = "";
        activeSubtitle = "";
        activeTitleTime = 0;
        activeActionbar = "";
        activeActionbarTime = 0;
        hudStateVersion.incrementAndGet();
    }

    /**
     * Records a stream entry into the bounded ring buffer (and specialized toast/hud buffers)
     * and publishes it to {@link MindContext}. Public for direct unit testing.
     */
    public long recordEntry(String topic, String kind, String severity, JsonObject data) {
        return recordAndPublish(topic, kind, severity, data != null ? data.deepCopy() : new JsonObject());
    }

    private long recordAndPublish(String topic, String kind, String severity, JsonObject data) {
        long seq = seqGen.incrementAndGet();
        long ts = System.currentTimeMillis();
        StreamEntry entry = new StreamEntry(seq, ts, topic, kind, severity, data);
        synchronized (lock) {
            appendBounded(ringBuffer, entry, capacity);
            if ("toast".equals(topic)) {
                appendBounded(toastBuffer, entry, TOAST_BUFFER_CAPACITY);
            } else if ("title".equals(topic)) {
                appendBounded(hudBuffer, entry, HUD_BUFFER_CAPACITY);
            }
        }
        // Publish outside lock to avoid deadlock with downstream subscribers.
        MindContext ctx = MindContext.get();
        if (ctx.hasEventSink()) {
            JsonObject payload = entry.toJson();
            if (ctx.events() instanceof EventBusStream bus) {
                bus.publishOwned(topic, severity, payload);
            } else {
                ctx.publish(topic, severity, payload);
            }
        }
        return seq;
    }

    private static void appendBounded(Deque<StreamEntry> deque, StreamEntry entry, int max) {
        if (deque.size() >= max) {
            deque.pollFirst();
        }
        deque.addLast(entry);
    }

    public int clear() {
        int cleared;
        synchronized (lock) {
            cleared = ringBuffer.size();
            ringBuffer.clear();
            toastBuffer.clear();
            hudBuffer.clear();
        }
        return cleared;
    }

    private JsonObject rpcChatRecent(JsonObject params) {
        long since = JsonUtil.getLong(params, "since", 0L);
        int limit = Math.max(1, Math.min(capacity, JsonUtil.getInt(params, "limit", DEFAULT_CHAT_LIMIT)));
        String search = normalizeLower(JsonUtil.getString(params, "search", null));
        String kindFilter = normalizeLower(JsonUtil.getString(params, "kind", "chat"));
        boolean includeToasts = JsonUtil.getBool(params, "includeToasts", false);
        boolean includeTitles = JsonUtil.getBool(params, "includeTitles", false);
        boolean includeSession = JsonUtil.getBool(params, "includeSession", false);

        List<StreamEntry> page = new ArrayList<>(Math.min(limit, 64));
        boolean hasMore = false;
        long currentLastSeq;
        synchronized (lock) {
            currentLastSeq = seqGen.get();
            if (since <= 0L || since < currentLastSeq) {
                if (since > 0L) {
                    for (StreamEntry e : ringBuffer) {
                        if (e.seq() <= since) {
                            continue;
                        }
                        if (!matchesKindFilter(e, kindFilter, includeToasts, includeTitles, includeSession)) {
                            continue;
                        }
                        if (search != null && !e.matchesSearch(search)) {
                            continue;
                        }
                        if (page.size() >= limit) {
                            hasMore = true;
                            break;
                        }
                        page.add(e);
                    }
                } else {
                    Iterator<StreamEntry> it = ringBuffer.descendingIterator();
                    while (it.hasNext()) {
                        StreamEntry e = it.next();
                        if (!matchesKindFilter(e, kindFilter, includeToasts, includeTitles, includeSession)) {
                            continue;
                        }
                        if (search != null && !e.matchesSearch(search)) {
                            continue;
                        }
                        if (page.size() >= limit) {
                            hasMore = true;
                            break;
                        }
                        page.add(e);
                    }
                    Collections.reverse(page);
                }
            }
        }

        return buildPageResponse("entries", page, hasMore, since, currentLastSeq);
    }

    private JsonObject rpcToastsRecent(JsonObject params) {
        long since = JsonUtil.getLong(params, "since", 0L);
        int limit = Math.max(1, Math.min(TOAST_BUFFER_CAPACITY, JsonUtil.getInt(params, "limit", DEFAULT_SUB_LIMIT)));
        String typeFilter = normalizeLower(JsonUtil.getString(params, "type", null));
        String search = normalizeLower(JsonUtil.getString(params, "search", null));

        List<StreamEntry> page = new ArrayList<>(Math.min(limit, 64));
        boolean hasMore = false;
        long currentLastSeq;
        synchronized (lock) {
            currentLastSeq = seqGen.get();
            if (since <= 0L || since < currentLastSeq) {
                if (since > 0L) {
                    for (StreamEntry e : toastBuffer) {
                        if (e.seq() <= since) {
                            continue;
                        }
                        if (typeFilter != null && !JsonUtil.getString(e.data(), "toastType", "").equalsIgnoreCase(typeFilter)) {
                            continue;
                        }
                        if (search != null && !e.matchesSearch(search)) {
                            continue;
                        }
                        if (page.size() >= limit) {
                            hasMore = true;
                            break;
                        }
                        page.add(e);
                    }
                } else {
                    Iterator<StreamEntry> it = toastBuffer.descendingIterator();
                    while (it.hasNext()) {
                        StreamEntry e = it.next();
                        if (typeFilter != null && !JsonUtil.getString(e.data(), "toastType", "").equalsIgnoreCase(typeFilter)) {
                            continue;
                        }
                        if (search != null && !e.matchesSearch(search)) {
                            continue;
                        }
                        if (page.size() >= limit) {
                            hasMore = true;
                            break;
                        }
                        page.add(e);
                    }
                    Collections.reverse(page);
                }
            }
        }

        return buildPageResponse("toasts", page, hasMore, since, currentLastSeq);
    }

    private JsonObject rpcHudMessages(JsonObject params) {
        long since = JsonUtil.getLong(params, "since", 0L);
        int limit = Math.max(1, Math.min(HUD_BUFFER_CAPACITY, JsonUtil.getInt(params, "limit", DEFAULT_SUB_LIMIT)));
        boolean includeHistory = JsonUtil.getBool(params, "includeHistory", true);

        JsonObject active = buildActiveHudSnapshot();

        List<StreamEntry> page = new ArrayList<>(includeHistory ? Math.min(limit, 64) : 0);
        boolean hasMore = false;
        long currentLastSeq;
        synchronized (lock) {
            currentLastSeq = seqGen.get();
            if (includeHistory && (since <= 0L || since < currentLastSeq)) {
                if (since > 0L) {
                    for (StreamEntry e : hudBuffer) {
                        if (e.seq() <= since) {
                            continue;
                        }
                        if (page.size() >= limit) {
                            hasMore = true;
                            break;
                        }
                        page.add(e);
                    }
                } else {
                    Iterator<StreamEntry> it = hudBuffer.descendingIterator();
                    while (it.hasNext()) {
                        StreamEntry e = it.next();
                        if (page.size() >= limit) {
                            hasMore = true;
                            break;
                        }
                        page.add(e);
                    }
                    Collections.reverse(page);
                }
            }
        }

        JsonObject out = buildPageResponse("history", page, hasMore, since, currentLastSeq);
        out.add("active", active);
        return out;
    }

    private JsonObject buildActiveHudSnapshot() {
        long version = hudStateVersion.get();
        CachedActiveHud cached = cachedActiveHud;
        if (cached != null && cached.version == version) {
            hudActiveCacheHits.incrementAndGet();
            return cached.json.deepCopy();
        }
        JsonObject active = new JsonObject();
        active.addProperty("title", activeTitle);
        active.addProperty("subtitle", activeSubtitle);
        active.addProperty("titleTime", activeTitleTime);
        active.addProperty("fadeIn", activeFadeIn);
        active.addProperty("stay", activeStay);
        active.addProperty("fadeOut", activeFadeOut);
        active.addProperty("actionbar", activeActionbar);
        active.addProperty("actionbarTime", activeActionbarTime);
        active.addProperty("animateActionbarColor", activeAnimateOverlay);
        active.addProperty("reflectionOk", isHudReflectionOk());
        cachedActiveHud = new CachedActiveHud(version, active);
        return active.deepCopy();
    }

    private boolean isHudReflectionOk() {
        Boolean cached = cachedHudReflectionOk;
        if (cached != null) {
            return cached;
        }
        boolean ok;
        try {
            ok = ReflectionCache.HUD_OK;
        } catch (Throwable ignored) {
            ok = false;
        }
        cachedHudReflectionOk = ok;
        return ok;
    }

    public long hudActiveCacheHitsForTests() {
        return hudActiveCacheHits.get();
    }

    private JsonObject rpcChatClear(JsonObject params) {
        int cleared = clear();
        JsonObject out = JsonUtil.ok();
        out.addProperty("cleared", cleared);
        out.addProperty("lastSeq", seqGen.get());
        return out;
    }

    private JsonObject rpcChatSend(JsonObject params) {
        String raw = JsonUtil.getString(params, "message", null);
        if (raw == null) {
            raw = JsonUtil.getString(params, "text", null);
        }
        if (raw == null) {
            raw = JsonUtil.getString(params, "command", null);
        }
        if (raw == null || raw.isBlank()) {
            return JsonUtil.err("INVALID_PARAMS", "message is required");
        }
        String message = raw.trim();
        boolean isCommand = message.startsWith("/");
        if (!isCommand && message.length() > MAX_VANILLA_CHAT_LEN) {
            return JsonUtil.err("MESSAGE_TOO_LONG", "Chat message exceeds " + MAX_VANILLA_CHAT_LEN + " characters");
        }
        if (isCommand && message.length() > MAX_COMMAND_LEN) {
            return JsonUtil.err("COMMAND_TOO_LONG", "Command exceeds " + MAX_COMMAND_LEN + " characters");
        }

        Minecraft mc;
        try {
            mc = Minecraft.getInstance();
        } catch (Throwable t) {
            return JsonUtil.err("CLIENT_UNAVAILABLE", "Minecraft client instance unavailable");
        }
        if (mc == null) {
            return JsonUtil.err("CLIENT_UNAVAILABLE", "Minecraft client instance is null");
        }

        if (mc.isSameThread()) {
            return executeChatSendOnMainThread(mc, message, isCommand);
        }

        CompletableFuture<JsonObject> future = new CompletableFuture<>();
        mc.execute(() -> {
            try {
                future.complete(executeChatSendOnMainThread(mc, message, isCommand));
            } catch (Throwable t) {
                future.complete(JsonUtil.err("SEND_FAILED", t.toString()));
            }
        });
        try {
            return future.get(5L, TimeUnit.SECONDS);
        } catch (Exception e) {
            return JsonUtil.err("TIMEOUT", "Timed out dispatching chat.send on client thread: " + e.getMessage());
        }
    }

    private JsonObject executeChatSendOnMainThread(Minecraft mc, String message, boolean isCommand) {
        ClientPacketListener conn = mc.getConnection();
        if (conn == null || mc.player == null) {
            return JsonUtil.err("NOT_IN_WORLD", "No active world connection");
        }
        if (isCommand) {
            String cmd = message.substring(1).trim();
            if (cmd.isEmpty()) {
                return JsonUtil.err("INVALID_PARAMS", "Command body is empty");
            }
            conn.sendCommand(cmd);
            JsonObject recorded = new JsonObject();
            recorded.addProperty("direction", "outgoing");
            recorded.addProperty("message", "/" + cmd);
            recorded.addProperty("isCommand", true);
            recorded.addProperty("source", "rpc");
            recordAndPublish("chat", "command_outgoing", "INFO", recorded);

            JsonObject out = JsonUtil.ok();
            out.addProperty("type", "command");
            out.addProperty("message", "/" + cmd);
            return out;
        }
        conn.sendChat(message);
        JsonObject recorded = new JsonObject();
        recorded.addProperty("direction", "outgoing");
        recorded.addProperty("message", message);
        recorded.addProperty("isCommand", false);
        recorded.addProperty("source", "rpc");
        recordAndPublish("chat", "chat_outgoing", "INFO", recorded);

        JsonObject out = JsonUtil.ok();
        out.addProperty("type", "chat");
        out.addProperty("message", message);
        return out;
    }

    private JsonObject buildPageResponse(String arrayKey, List<StreamEntry> page, boolean hasMore, long since, long currentLastSeq) {
        JsonArray arr = new JsonArray();
        long nextSince = since > 0L ? since : currentLastSeq;
        for (int i = 0; i < page.size(); i++) {
            StreamEntry e = page.get(i);
            arr.add(e.toJson());
            if (e.seq() > nextSince) {
                nextSince = e.seq();
            }
        }
        if (since <= 0L && currentLastSeq > nextSince) {
            nextSince = currentLastSeq;
        }

        JsonObject out = JsonUtil.ok();
        out.add(arrayKey, arr);
        out.addProperty("count", arr.size());
        out.addProperty("lastSeq", currentLastSeq);
        out.addProperty("nextSince", nextSince);
        out.addProperty("hasMore", hasMore);
        return out;
    }

    private static boolean matchesKindFilter(
            StreamEntry e,
            String kindFilter,
            boolean includeToasts,
            boolean includeTitles,
            boolean includeSession
    ) {
        if ("all".equals(kindFilter)) {
            return true;
        }
        if ("toast".equals(kindFilter)) {
            return "toast".equals(e.topic());
        }
        if ("title".equals(kindFilter) || "hud".equals(kindFilter)) {
            return "title".equals(e.topic());
        }
        if ("session".equals(kindFilter)) {
            return "session".equals(e.topic());
        }
        if ("player".equals(kindFilter)) {
            return "chat_player".equals(e.kind());
        }
        if ("system".equals(kindFilter)) {
            return "chat_system".equals(e.kind()) || "chat_overlay".equals(e.kind());
        }
        if ("outgoing".equals(kindFilter)) {
            return "chat_outgoing".equals(e.kind()) || "command_outgoing".equals(e.kind());
        }
        // Default "chat" filter includes chat entries plus any explicitly requested extra topics.
        if ("chat".equals(e.topic())) {
            return true;
        }
        if (includeToasts && "toast".equals(e.topic())) {
            return true;
        }
        if (includeTitles && "title".equals(e.topic())) {
            return true;
        }
        return includeSession && "session".equals(e.topic());
    }

    private JsonObject describeToast(Toast toast) {
        JsonObject out = new JsonObject();
        out.addProperty("toastClass", toast.getClass().getName());
        out.addProperty("simpleName", toast.getClass().getSimpleName());
        out.addProperty("width", toast.width());
        out.addProperty("height", toast.height());
        Object token = toast.getToken();
        if (token != null && token != Toast.NO_TOKEN && !(token instanceof SystemToast.SystemToastId)) {
            out.addProperty("token", token.toString());
        }

        if (toast instanceof AdvancementToast advToast) {
            out.addProperty("toastType", "advancement");
            populateAdvancementToast(advToast, out);
        } else if (toast instanceof RecipeToast recipeToast) {
            out.addProperty("toastType", "recipe");
            populateRecipeToast(recipeToast, out);
        } else if (toast instanceof SystemToast sysToast) {
            out.addProperty("toastType", "system");
            populateSystemToast(sysToast, out);
        } else if (toast instanceof TutorialToast tutToast) {
            out.addProperty("toastType", "tutorial");
            populateTutorialToast(tutToast, out);
        } else {
            out.addProperty("toastType", "modded");
            populateGenericToast(toast, out);
        }
        return out;
    }

    private void populateAdvancementToast(AdvancementToast toast, JsonObject out) {
        try {
            if (ReflectionCache.ADV_HOLDER != null) {
                Object holderObj = ReflectionCache.ADV_HOLDER.invokeExact(toast);
                if (holderObj instanceof AdvancementHolder holder) {
                    out.addProperty("advancementId", holder.id().toString());
                    DisplayInfo display = holder.value().display().orElse(null);
                    if (display != null) {
                        out.addProperty("title", display.title().getString());
                        out.addProperty("description", display.description().getString());
                        out.addProperty("frame", display.type().name().toLowerCase(Locale.ROOT));
                        out.addProperty("showToast", display.showToast());
                        out.addProperty("announceToChat", display.announceToChat());
                    }
                }
            }
            if (ReflectionCache.ADV_ICON != null) {
                Object iconObj = ReflectionCache.ADV_ICON.invokeExact(toast);
                if (iconObj instanceof ItemStack stack && !stack.isEmpty()) {
                    out.addProperty("iconItem", BuiltInRegistries.ITEM.getKey(stack.getItem()).toString());
                    out.addProperty("iconName", stack.getHoverName().getString());
                }
            }
        } catch (Throwable ignored) {
        }
    }

    private void populateRecipeToast(RecipeToast toast, JsonObject out) {
        try {
            if (ReflectionCache.RECIPE_ITEMS == null) {
                return;
            }
            Object raw = ReflectionCache.RECIPE_ITEMS.invokeExact(toast);
            if (!(raw instanceof List<?> list)) {
                return;
            }
            out.addProperty("recipeCount", list.size());
            JsonArray items = new JsonArray();
            int start = Math.max(0, list.size() - 5);
            for (int i = start; i < list.size(); i++) {
                Object entry = list.get(i);
                if (entry == null) {
                    continue;
                }
                JsonObject itemObj = new JsonObject();
                try {
                    RecipeEntryHandles handles = resolveRecipeEntryHandles(entry.getClass());
                    if (handles.unlockedItem() != null) {
                        Object unlocked = handles.unlockedItem().invokeExact(entry);
                        if (unlocked instanceof ItemStack stack && !stack.isEmpty()) {
                            itemObj.addProperty("item", BuiltInRegistries.ITEM.getKey(stack.getItem()).toString());
                            itemObj.addProperty("name", stack.getHoverName().getString());
                        }
                    }
                    if (handles.categoryItem() != null) {
                        Object category = handles.categoryItem().invokeExact(entry);
                        if (category instanceof ItemStack catStack && !catStack.isEmpty()) {
                            itemObj.addProperty("categoryItem", BuiltInRegistries.ITEM.getKey(catStack.getItem()).toString());
                        }
                    }
                } catch (Throwable ignored) {
                }
                if (itemObj.size() > 0) {
                    items.add(itemObj);
                }
            }
            out.add("items", items);
            out.addProperty("title", "New Recipes Unlocked");
        } catch (Throwable ignored) {
        }
    }

    private static RecipeEntryHandles resolveRecipeEntryHandles(Class<?> entryClass) {
        return RECIPE_ENTRY_HANDLES_CACHE.get(entryClass);
    }

    private static MethodHandle unreflectNoArg(MethodHandles.Lookup lookup, Class<?> cls, String name) {
        try {
            java.lang.reflect.Method m = cls.getDeclaredMethod(name);
            m.setAccessible(true);
            return lookup.unreflect(m).asType(MethodType.methodType(Object.class, Object.class));
        } catch (Throwable ignored) {
            return null;
        }
    }

    private void populateSystemToast(SystemToast toast, JsonObject out) {
        try {
            if (ReflectionCache.SYS_ID != null) {
                Object idObj = ReflectionCache.SYS_ID.invokeExact(toast);
                String name = idObj != null
                        ? ReflectionCache.SYSTEM_TOAST_ID_NAMES.getOrDefault(idObj, idObj.toString())
                        : "UNKNOWN";
                out.addProperty("toastId", name);
            }
            if (ReflectionCache.SYS_TITLE_LINES != null) {
                out.addProperty("title", joinFormattedLines(ReflectionCache.SYS_TITLE_LINES.invokeExact(toast)));
            }
            if (ReflectionCache.SYS_MESSAGE_LINES != null) {
                out.addProperty("description", joinFormattedLines(ReflectionCache.SYS_MESSAGE_LINES.invokeExact(toast)));
            }
        } catch (Throwable ignored) {
        }
    }

    private void populateTutorialToast(TutorialToast toast, JsonObject out) {
        try {
            if (ReflectionCache.TUT_ICON != null) {
                Object icon = ReflectionCache.TUT_ICON.invokeExact(toast);
                if (icon != null) {
                    out.addProperty("icon", icon.toString());
                }
            }
            if (ReflectionCache.TUT_LINES != null) {
                out.addProperty("title", joinFormattedLines(ReflectionCache.TUT_LINES.invokeExact(toast)));
            }
            if (ReflectionCache.TUT_PROGRESSABLE != null) {
                out.addProperty("progressable", (boolean) ReflectionCache.TUT_PROGRESSABLE.invokeExact(toast));
            }
            if (ReflectionCache.TUT_PROGRESS != null) {
                out.addProperty("progress", (float) ReflectionCache.TUT_PROGRESS.invokeExact(toast));
            }
        } catch (Throwable ignored) {
        }
    }

    private void populateGenericToast(Toast toast, JsonObject out) {
        populateGenericToastObject(toast, out);
    }

    /**
     * Pure reflection helper for modded toasts using per-class {@link ClassValue}-cached {@link MethodHandle}s.
     * Package-private/public for direct unit testing without Minecraft client bootstrap.
     */
    public static void populateGenericToastObject(Object toast, JsonObject out) {
        if (toast == null || out == null) {
            return;
        }
        GenericToastField[] fields = GENERIC_TOAST_FIELDS_CACHE.get(toast.getClass());
        for (int i = 0; i < fields.length; i++) {
            GenericToastField gf = fields[i];
            try {
                Object v = gf.read(toast);
                if (v instanceof Component c) {
                    out.addProperty(gf.name(), c.getString());
                } else if (v instanceof String s && !s.isEmpty()) {
                    out.addProperty(gf.name(), s);
                } else if (v instanceof List<?> list && !list.isEmpty() && list.getFirst() instanceof FormattedCharSequence) {
                    out.addProperty(gf.name(), joinFormattedLines(list));
                }
            } catch (Throwable ignored) {
            }
        }
    }

    private JsonObject buildSessionData(String action, ClientPlayerNetworkEvent event) {
        JsonObject data = new JsonObject();
        data.addProperty("action", action);
        if (event != null && event.getPlayer() != null) {
            data.addProperty("playerName", event.getPlayer().getName().getString());
            if (event.getPlayer().getUUID() != null) {
                data.addProperty("playerUuid", event.getPlayer().getUUID().toString());
            }
        }
        try {
            Minecraft mc = Minecraft.getInstance();
            if (mc != null) {
                boolean sp = mc.hasSingleplayerServer();
                data.addProperty("singleplayer", sp);
                if (sp && mc.getSingleplayerServer() != null) {
                    data.addProperty("worldName", mc.getSingleplayerServer().getWorldData().getLevelName());
                } else {
                    ServerData sd = mc.getCurrentServer();
                    if (sd != null) {
                        data.addProperty("serverName", sd.name);
                        data.addProperty("serverIp", sd.ip);
                    }
                }
            }
        } catch (Throwable ignored) {
        }
        return data;
    }

    private static String joinFormattedLines(Object listObj) {
        if (!(listObj instanceof List<?> list) || list.isEmpty()) {
            return "";
        }
        StringBuilder sb = new StringBuilder();
        for (Object item : list) {
            if (item instanceof FormattedCharSequence seq) {
                if (sb.length() > 0) {
                    sb.append('\n');
                }
                sb.append(formattedToString(seq));
            }
        }
        return sb.toString();
    }

    /**
     * Converts a MC 26.4 {@link FormattedCharSequence} into a plain string.
     */
    public static String formattedToString(FormattedCharSequence seq) {
        if (seq == null) {
            return "";
        }
        StringBuilder sb = new StringBuilder();
        seq.accept((index, style, codePoint) -> {
            sb.appendCodePoint(codePoint);
            return true;
        });
        return sb.toString();
    }

    private static String normalizeLower(String s) {
        if (s == null || s.isBlank()) {
            return null;
        }
        return s.trim().toLowerCase(Locale.ROOT);
    }
}
