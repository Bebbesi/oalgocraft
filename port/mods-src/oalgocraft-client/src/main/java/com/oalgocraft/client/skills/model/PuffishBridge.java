package com.oalgocraft.client.skills.model;

import java.lang.reflect.Constructor;
import java.lang.reflect.Field;
import java.lang.reflect.Method;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.Map;
import java.util.Optional;
import java.util.Set;
import java.util.regex.Pattern;
import java.util.stream.Stream;
import net.minecraft.client.KeyMapping;
import net.minecraft.client.Minecraft;
import net.minecraft.client.gui.screens.Screen;
import net.minecraft.client.input.KeyEvent;
import net.minecraft.network.chat.Component;
import net.minecraft.resources.Identifier;
import net.minecraft.server.permissions.Permissions;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * Clean-room reflective bridge to {@code puffish_skills} ({@code Puffish-Suite-26.4.jar}).
 * Contains ZERO compile-time imports or constant-pool class references to {@code net.puffish.*},
 * and ZERO OpenGL/GLFW/RenderSystem calls. Degrades gracefully when Puffish is absent.
 */
public final class PuffishBridge {
    private static final Logger LOGGER = LoggerFactory.getLogger("oalgocraft-skills");

    public static final String UI_ENABLED_PROPERTY = "oalgocraft.skills.ui";
    public static final String CLASSES_CATEGORY_ID = ConstellationMetaLoader.DEFAULT_CATEGORY_ID;

    private static final String CLS_SKILLS_CLIENT_MOD = "net.puffish.skillsmod.client.SkillsClientMod";
    private static final String CLS_SCREEN_DATA = "net.puffish.skillsmod.client.data.ClientSkillScreenData";
    private static final String CLS_CATEGORY_DATA = "net.puffish.skillsmod.client.data.ClientCategoryData";
    private static final String CLS_CATEGORY_CONFIG = "net.puffish.skillsmod.client.config.ClientCategoryConfig";
    private static final String CLS_SKILL_CONFIG = "net.puffish.skillsmod.client.config.skill.ClientSkillConfig";
    private static final String CLS_SKILL_DEF_CONFIG = "net.puffish.skillsmod.client.config.skill.ClientSkillDefinitionConfig";
    private static final String CLS_PACKET_SENDER = "net.puffish.skillsmod.client.network.ClientPacketSender";
    private static final String CLS_OUT_PACKET = "net.puffish.skillsmod.network.OutPacket";
    private static final String CLS_SKILL_CLICK_PACKET = "net.puffish.skillsmod.client.network.packets.out.SkillClickOutPacket";
    private static final String CLS_VANILLA_SCREEN = "net.puffish.skillsmod.client.gui.SkillsScreen";

    private static final Pattern SAFE_IDENTIFIER_PATTERN = Pattern.compile("^[a-z0-9_.-]+:[a-z0-9_./-]+$");

    private PuffishBridge() {}

    /**
     * Immutable handle bundling the Puffish client mod instance, {@code ClientSkillScreenData},
     * and active category ID. All fields are untyped {@link Object} to avoid hard Puffish linkage.
     */
    public record SessionHandle(Object skillsClientMod, Object screenData, String categoryId) {
        public SessionHandle {
            categoryId = (categoryId == null || categoryId.isBlank())
                    ? CLASSES_CATEGORY_ID
                    : categoryId;
        }
    }

    /**
     * Returns {@code true} unless {@code -Doalgocraft.skills.ui=false} is explicitly set.
     */
    public static boolean isEnabled() {
        String raw = System.getProperty(UI_ENABLED_PROPERTY, "true");
        return !"false".equalsIgnoreCase(raw == null ? "true" : raw.trim());
    }

    /**
     * Returns {@code true} if Puffish Skills client classes are present on the runtime classpath.
     */
    public static boolean isPuffishAvailable() {
        return loadClassOrNull(CLS_SKILLS_CLIENT_MOD) != null;
    }

    /**
     * Determines whether the Puffish open-screen hook should intercept and display
     * {@code OalgoSkillsScreen} for {@code puffish_skills:classes}.
     */
    public static boolean shouldIntercept(
            Object skillsClientMod,
            Object screenData,
            Optional<Identifier> requestedCategoryId) {
        if (!isEnabled()) {
            return false;
        }
        Object resolvedData = resolveScreenData(
                screenData != null ? screenData : skillsClientMod);
        if (resolvedData == null) {
            return false;
        }

        if (requestedCategoryId != null && requestedCategoryId.isPresent()) {
            String requested = requestedCategoryId.get().toString();
            if (!CLASSES_CATEGORY_ID.equals(requested)) {
                return false;
            }
            return resolveCategoryDataFromScreenData(resolvedData, CLASSES_CATEGORY_ID) != null;
        }

        Object classesCategory = resolveCategoryDataFromScreenData(resolvedData, CLASSES_CATEGORY_ID);
        if (classesCategory == null) {
            return false;
        }

        try {
            ClassLoader cl = resolvedData.getClass().getClassLoader();
            Class<?> screenDataCls = loadClassOrNull(CLS_SCREEN_DATA, cl);
            Class<?> catDataCls = loadClassOrNull(CLS_CATEGORY_DATA, cl);
            if (screenDataCls == null || catDataCls == null) {
                return false;
            }
            int count = invokeInt(screenDataCls.getMethod("getCategoriesCount"), resolvedData, 0);
            if (count <= 1) {
                return true;
            }
            Method getLastOpen = catDataCls.getMethod("getLastOpen");
            long classesLastOpen = invokeLong(getLastOpen, classesCategory, 0L);
            Object streamObj = screenDataCls.getMethod("streamCategories").invoke(resolvedData);
            if (streamObj instanceof Stream<?> stream) {
                try (Stream<?> s = stream) {
                    boolean anotherMoreRecent = s.anyMatch(cat ->
                            cat != null
                                    && cat != classesCategory
                                    && invokeLong(getLastOpen, cat, Long.MIN_VALUE) > classesLastOpen);
                    return !anotherMoreRecent;
                }
            }
            return true;
        } catch (Throwable t) {
            LOGGER.debug("[oalgocraft-skills] shouldIntercept check fell back cleanly: {}", t.toString());
            return false;
        }
    }

    /**
     * Creates a live {@link PuffishUiAdapter} bound to the given Puffish objects and category.
     */
    public static PuffishUiAdapter createAdapter(
            Object skillsClientMod,
            Object screenData,
            Optional<Identifier> requestedCategoryId) {
        String catId = (requestedCategoryId != null && requestedCategoryId.isPresent())
                ? requestedCategoryId.get().toString()
                : CLASSES_CATEGORY_ID;
        return createAdapter(skillsClientMod, screenData, catId);
    }

    /**
     * Creates a live {@link PuffishUiAdapter} bound to the given Puffish objects and category ID.
     */
    public static PuffishUiAdapter createAdapter(
            Object skillsClientMod,
            Object screenData,
            String categoryId) {
        SessionHandle handle = new SessionHandle(skillsClientMod, screenData, categoryId);
        return new ReflectiveAdapter(handle);
    }

    /**
     * Reads an immutable {@link SkillsStateSnapshot} using cached {@link ConstellationMetaLoader#load()}.
     */
    public static SkillsStateSnapshot readSnapshot(Object screenOrSession) {
        return readSnapshot(screenOrSession, ConstellationMetaLoader.load());
    }

    /**
     * Reads an immutable {@link SkillsStateSnapshot} from a {@link SessionHandle},
     * {@link PuffishUiAdapter}, {@code SkillsClientMod}, {@code ClientSkillScreenData}, or
     * {@code ClientCategoryData}. Returns {@link SkillsStateSnapshot#EMPTY} if unavailable.
     */
    public static SkillsStateSnapshot readSnapshot(Object screenOrSession, ConstellationMeta meta) {
        if (screenOrSession == null) {
            return SkillsStateSnapshot.EMPTY;
        }
        ConstellationMeta activeMeta = meta == null ? ConstellationMeta.EMPTY : meta;
        if (screenOrSession instanceof PuffishUiAdapter adapter) {
            return adapter.readSnapshot(activeMeta);
        }

        String categoryId = resolveCategoryId(screenOrSession);
        Object categoryData = resolveCategoryData(screenOrSession, categoryId);
        if (categoryData == null) {
            return SkillsStateSnapshot.EMPTY;
        }

        try {
            ClassLoader cl = categoryData.getClass().getClassLoader();
            Class<?> catDataCls = loadClassOrNull(CLS_CATEGORY_DATA, cl);
            Class<?> catCfgCls = loadClassOrNull(CLS_CATEGORY_CONFIG, cl);
            Class<?> skillCfgCls = loadClassOrNull(CLS_SKILL_CONFIG, cl);
            Class<?> defCfgCls = loadClassOrNull(CLS_SKILL_DEF_CONFIG, cl);
            if (catDataCls == null || catCfgCls == null || skillCfgCls == null || defCfgCls == null) {
                return SkillsStateSnapshot.EMPTY;
            }

            Object config = catDataCls.getMethod("getConfig").invoke(categoryData);
            if (config == null) {
                return SkillsStateSnapshot.EMPTY;
            }

            Object idObj = catCfgCls.getMethod("id").invoke(config);
            String activeCategoryId = idObj != null ? idObj.toString() : categoryId;

            int pointsLeft = Math.max(0, invokeInt(catDataCls.getMethod("getPointsLeft"), categoryData, 0));
            int spentPoints = Math.max(0, invokeInt(catDataCls.getMethod("getSpentPoints"), categoryData, 0));
            int earnedPoints = Math.max(0, invokeInt(catDataCls.getMethod("getEarnedPoints"), categoryData, 0));
            int totalPoints = Math.max(earnedPoints, spentPoints + pointsLeft);
            int spentPointsLimit = invokeInt(catCfgCls.getMethod("spentPointsLimit"), config, -1);
            int level = Math.max(0, invokeInt(catDataCls.getMethod("getCurrentLevel"), categoryData, 0));
            int levelLimit = invokeInt(catCfgCls.getMethod("levelLimit"), config, -1);
            boolean hasExperience = invokeBool(catDataCls.getMethod("hasExperience"), categoryData, false);
            int xp = Math.max(0, invokeInt(catDataCls.getMethod("getCurrentExperience"), categoryData, 0));
            int xpNeeded = Math.max(0, invokeInt(catDataCls.getMethod("getRequiredExperience"), categoryData, 0));
            float xpProgress = invokeFloat(catDataCls.getMethod("getExperienceProgress"), categoryData, 0.0f);

            Map<?, ?> skillsMap = asMap(catCfgCls.getMethod("skills").invoke(config));
            Map<?, ?> defsMap = asMap(catCfgCls.getMethod("definitions").invoke(config));

            Method getSkillState = catDataCls.getMethod("getSkillState", skillCfgCls);
            Method getDefinitionId = skillCfgCls.getMethod("definitionId");
            Method defTitle = defCfgCls.getMethod("title");
            Method defDescription = defCfgCls.getMethod("description");
            Method defExtraDescription = defCfgCls.getMethod("extraDescription");
            Method defCost = defCfgCls.getMethod("cost");
            Method defReqSkills = defCfgCls.getMethod("requiredSkills");
            Method defReqPoints = defCfgCls.getMethod("requiredPoints");
            Method defReqSpent = defCfgCls.getMethod("requiredSpentPoints");
            Method defReqExclusions = defCfgCls.getMethod("requiredExclusions");

            Set<String> allNodeIds = new LinkedHashSet<>();
            allNodeIds.addAll(activeMeta.nodes().keySet());
            for (Object key : skillsMap.keySet()) {
                if (key instanceof String s && !s.isBlank()) {
                    allNodeIds.add(s);
                }
            }

            Map<String, SkillNodeState> nodeStates = new LinkedHashMap<>(allNodeIds.size());
            Map<String, SkillDefinitionInfo> definitions = new LinkedHashMap<>(allNodeIds.size());
            Set<String> missingModIds = new LinkedHashSet<>();

            for (String nodeId : allNodeIds) {
                Object skillCfg = skillsMap.get(nodeId);
                if (skillCfg == null) {
                    nodeStates.put(nodeId, SkillNodeState.EXCLUDED);
                    missingModIds.add(nodeId);
                    definitions.put(nodeId, SkillDefinitionInfo.missingMod(activeMeta.nodeOrNull(nodeId)));
                    continue;
                }

                Object rawState = getSkillState.invoke(categoryData, skillCfg);
                SkillNodeState state = (rawState instanceof Enum<?> e)
                        ? SkillNodeState.fromName(e.name())
                        : SkillNodeState.LOCKED;
                nodeStates.put(nodeId, state);

                Object defIdObj = getDefinitionId.invoke(skillCfg);
                Object defCfg = defIdObj != null ? defsMap.get(defIdObj) : null;
                if (defCfg != null) {
                    NodeMeta nodeMeta = activeMeta.nodeOrNull(nodeId);
                    int fallbackCost = nodeMeta != null ? nodeMeta.cost() : 1;
                    int fallbackReqSpent = nodeMeta != null ? nodeMeta.requiredSpentPoints() : 0;
                    definitions.put(nodeId, new SkillDefinitionInfo(
                            nodeId,
                            componentText(defTitle.invoke(defCfg)),
                            componentText(defDescription.invoke(defCfg)),
                            componentText(defExtraDescription.invoke(defCfg)),
                            invokeInt(defCost, defCfg, fallbackCost),
                            invokeInt(defReqSkills, defCfg, 0),
                            invokeInt(defReqPoints, defCfg, 0),
                            invokeInt(defReqSpent, defCfg, fallbackReqSpent),
                            invokeInt(defReqExclusions, defCfg, 0),
                            true));
                }
            }

            boolean canReset = spentPoints > 0 && canLocalPlayerReset();
            return SkillsStateSnapshot.create(
                    activeCategoryId,
                    pointsLeft,
                    spentPoints,
                    totalPoints,
                    spentPointsLimit,
                    level,
                    levelLimit,
                    xp,
                    xpNeeded,
                    xpProgress,
                    hasExperience,
                    canReset,
                    nodeStates,
                    activeMeta,
                    definitions,
                    missingModIds,
                    System.currentTimeMillis());
        } catch (Throwable t) {
            LOGGER.warn("[oalgocraft-skills] Failed reading Puffish skills snapshot: {}", t.toString());
            return SkillsStateSnapshot.EMPTY;
        }
    }

    /**
     * Dispatches Puffish's {@code SkillClickOutPacket(categoryId, skillId)} via
     * {@code SkillsClientMod.getPacketSender().send(OutPacket)}.
     */
    public static boolean requestUnlock(Object handle, String skillId) {
        if (skillId == null || skillId.isBlank()) {
            return false;
        }
        if (handle instanceof PuffishUiAdapter adapter) {
            return adapter.requestUnlock(skillId);
        }

        String categoryId = resolveCategoryId(handle);
        try {
            Object clientMod = resolveSkillsClientMod(handle);
            if (clientMod == null) {
                return false;
            }
            ClassLoader cl = clientMod.getClass().getClassLoader();
            Class<?> clientModCls = loadClassOrNull(CLS_SKILLS_CLIENT_MOD, cl);
            Class<?> packetSenderCls = loadClassOrNull(CLS_PACKET_SENDER, cl);
            Class<?> outPacketCls = loadClassOrNull(CLS_OUT_PACKET, cl);
            Class<?> clickPacketCls = loadClassOrNull(CLS_SKILL_CLICK_PACKET, cl);
            if (clientModCls == null || packetSenderCls == null || outPacketCls == null || clickPacketCls == null) {
                return false;
            }

            Identifier catIdentifier = Identifier.tryParse(categoryId);
            if (catIdentifier == null) {
                return false;
            }

            Object packetSender = clientModCls.getMethod("getPacketSender").invoke(clientMod);
            if (packetSender == null) {
                return false;
            }

            Constructor<?> ctor = clickPacketCls.getConstructor(Identifier.class, String.class);
            Object packet = ctor.newInstance(catIdentifier, skillId);
            Method send = packetSenderCls.getMethod("send", outPacketCls);
            send.invoke(packetSender, packet);
            return true;
        } catch (Throwable t) {
            LOGGER.warn("[oalgocraft-skills] Failed sending Puffish unlock packet for {}: {}", skillId, t.toString());
            return false;
        }
    }

    /**
     * Sends {@code puffish_skills skills reset <player> <category>} via {@code LocalPlayer#connection}
     * when the local player has {@link Permissions#COMMANDS_GAMEMASTER}.
     * Puffish 0.19.2 has no dedicated client-to-server reset packet.
     */
    public static boolean requestReset(Object handle) {
        if (handle instanceof PuffishUiAdapter adapter) {
            return adapter.requestReset();
        }
        String categoryId = resolveCategoryId(handle);
        if (!SAFE_IDENTIFIER_PATTERN.matcher(categoryId).matches()) {
            return false;
        }
        try {
            Minecraft mc = Minecraft.getInstance();
            if (mc == null || mc.player == null || mc.player.connection == null) {
                return false;
            }
            if (!mc.player.permissions().hasPermission(Permissions.COMMANDS_GAMEMASTER)) {
                return false;
            }
            String playerName = mc.player.getScoreboardName();
            if (playerName == null || playerName.isBlank()) {
                return false;
            }
            mc.player.connection.sendCommand("puffish_skills skills reset " + playerName + " " + categoryId);
            return true;
        } catch (Throwable t) {
            LOGGER.warn("[oalgocraft-skills] Failed dispatching Puffish reset command: {}", t.toString());
            return false;
        }
    }

    /**
     * Directly constructs Puffish's vanilla {@code SkillsScreen(screenData, Optional.of(categoryId))}
     * and opens it via {@code Minecraft.getInstance().gui.setScreen(Screen)}, bypassing
     * {@code SkillsClientMod.openScreen} to guarantee zero recursion.
     */
    public static boolean openVanillaFallback(Object handle) {
        if (handle instanceof PuffishUiAdapter adapter) {
            return adapter.openVanillaFallback();
        }
        String categoryId = resolveCategoryId(handle);
        Object screenData = resolveScreenData(handle);
        if (screenData == null) {
            return false;
        }

        try {
            ClassLoader cl = screenData.getClass().getClassLoader();
            Class<?> screenDataCls = loadClassOrNull(CLS_SCREEN_DATA, cl);
            Class<?> vanillaScreenCls = loadClassOrNull(CLS_VANILLA_SCREEN, cl);
            if (screenDataCls == null || vanillaScreenCls == null) {
                return false;
            }
            Optional<Identifier> catOpt = Optional.ofNullable(Identifier.tryParse(categoryId));
            Constructor<?> ctor = vanillaScreenCls.getConstructor(screenDataCls, Optional.class);
            Object screenObj = ctor.newInstance(screenData, catOpt);
            if (!(screenObj instanceof Screen vanillaScreen)) {
                return false;
            }
            Minecraft mc = Minecraft.getInstance();
            if (mc == null || mc.gui == null) {
                return false;
            }
            mc.gui.setScreen(vanillaScreen);
            return true;
        } catch (Throwable t) {
            LOGGER.warn("[oalgocraft-skills] Failed opening vanilla Puffish SkillsScreen fallback: {}", t.toString());
            return false;
        }
    }

    /**
     * Updates Puffish's client-side unseen points indicator and last-opened timestamp when the
     * custom screen opens.
     */
    public static void notifyScreenOpened(Object handle) {
        if (handle instanceof PuffishUiAdapter adapter) {
            adapter.onScreenOpened();
            return;
        }
        String categoryId = resolveCategoryId(handle);
        Object categoryData = resolveCategoryData(handle, categoryId);
        if (categoryData == null) {
            return;
        }
        try {
            Class<?> catDataCls = loadClassOrNull(CLS_CATEGORY_DATA, categoryData.getClass().getClassLoader());
            if (catDataCls == null) {
                return;
            }
            catDataCls.getMethod("updateUnseenPoints").invoke(categoryData);
            catDataCls.getMethod("updateLastOpen").invoke(categoryData);
        } catch (Throwable t) {
            LOGGER.debug("[oalgocraft-skills] notifyScreenOpened skipped: {}", t.toString());
        }
    }

    /**
     * Returns {@code true} if the current local player can execute the Puffish reset command.
     * Always returns {@code false} in headless unit tests or non-OP multiplayer sessions.
     */
    public static boolean canLocalPlayerReset() {
        try {
            Minecraft mc = Minecraft.getInstance();
            return mc != null
                    && mc.player != null
                    && mc.player.connection != null
                    && mc.player.permissions().hasPermission(Permissions.COMMANDS_GAMEMASTER);
        } catch (Throwable ignored) {
            return false;
        }
    }

    /**
     * Checks whether {@code keyEvent} matches Puffish's configurable {@code OPEN_KEY_BINDING}
     * (default {@code K}) without a hard reference to {@code SkillsClientMod}.
     */
    public static boolean matchesOpenKey(KeyEvent keyEvent) {
        if (keyEvent == null) {
            return false;
        }
        try {
            Class<?> clientModCls = loadClassOrNull(CLS_SKILLS_CLIENT_MOD);
            if (clientModCls == null) {
                return false;
            }
            Field field = clientModCls.getField("OPEN_KEY_BINDING");
            Object val = field.get(null);
            return val instanceof KeyMapping mapping && mapping.matches(keyEvent);
        } catch (Throwable ignored) {
            return false;
        }
    }

    private static String resolveCategoryId(Object handle) {
        if (handle instanceof SessionHandle session) {
            return session.categoryId();
        }
        if (handle instanceof PuffishUiAdapter adapter) {
            return adapter.categoryId();
        }
        return CLASSES_CATEGORY_ID;
    }

    private static Object resolveSkillsClientMod(Object handle) {
        if (handle instanceof SessionHandle session && session.skillsClientMod() != null) {
            return session.skillsClientMod();
        }
        if (handle != null && CLS_SKILLS_CLIENT_MOD.equals(handle.getClass().getName())) {
            return handle;
        }
        try {
            Class<?> clientModCls = loadClassOrNull(CLS_SKILLS_CLIENT_MOD);
            if (clientModCls == null) {
                return null;
            }
            return clientModCls.getMethod("getInstance").invoke(null);
        } catch (Throwable ignored) {
            return null;
        }
    }

    private static Object resolveScreenData(Object handle) {
        if (handle instanceof SessionHandle session && session.screenData() != null) {
            return session.screenData();
        }
        if (handle != null && CLS_SCREEN_DATA.equals(handle.getClass().getName())) {
            return handle;
        }
        Object clientMod = resolveSkillsClientMod(handle);
        if (clientMod == null) {
            return null;
        }
        try {
            Method accessor = clientMod.getClass().getMethod("oalgo$getScreenData");
            return accessor.invoke(clientMod);
        } catch (NoSuchMethodException ignored) {
            // Unpatched Puffish JAR fallback: read private field reflectively.
            try {
                Field field = clientMod.getClass().getDeclaredField("screenData");
                field.setAccessible(true);
                return field.get(clientMod);
            } catch (Throwable t) {
                LOGGER.debug("[oalgocraft-skills] Could not resolve screenData field: {}", t.toString());
                return null;
            }
        } catch (Throwable t) {
            LOGGER.debug("[oalgocraft-skills] Could not invoke oalgo$getScreenData: {}", t.toString());
            return null;
        }
    }

    private static Object resolveCategoryData(Object handle, String categoryId) {
        if (handle != null && CLS_CATEGORY_DATA.equals(handle.getClass().getName())) {
            return handle;
        }
        Object screenData = resolveScreenData(handle);
        if (screenData == null) {
            return null;
        }
        return resolveCategoryDataFromScreenData(screenData, categoryId);
    }

    private static Object resolveCategoryDataFromScreenData(Object screenData, String categoryId) {
        if (screenData == null || categoryId == null || categoryId.isBlank()) {
            return null;
        }
        try {
            Class<?> screenDataCls = loadClassOrNull(CLS_SCREEN_DATA, screenData.getClass().getClassLoader());
            if (screenDataCls == null) {
                return null;
            }
            Identifier id = Identifier.tryParse(categoryId);
            if (id == null) {
                return null;
            }
            Object opt = screenDataCls.getMethod("getCategory", Identifier.class).invoke(screenData, id);
            if (opt instanceof Optional<?> o) {
                return o.orElse(null);
            }
            return null;
        } catch (Throwable t) {
            LOGGER.debug("[oalgocraft-skills] Failed resolving category {}: {}", categoryId, t.toString());
            return null;
        }
    }

    private static Class<?> loadClassOrNull(String className) {
        return loadClassOrNull(className, null);
    }

    private static Class<?> loadClassOrNull(String className, ClassLoader preferred) {
        if (preferred != null) {
            try {
                return Class.forName(className, false, preferred);
            } catch (Throwable ignored) {
                // Fall through to mod classloader / TCCL.
            }
        }
        try {
            return Class.forName(className, false, PuffishBridge.class.getClassLoader());
        } catch (Throwable ignored) {
            // Fall through to context classloader.
        }
        try {
            ClassLoader tccl = Thread.currentThread().getContextClassLoader();
            if (tccl != null && tccl != preferred && tccl != PuffishBridge.class.getClassLoader()) {
                return Class.forName(className, false, tccl);
            }
        } catch (Throwable ignored) {
            // Class not present.
        }
        return null;
    }

    private static String componentText(Object maybeComponent) {
        if (maybeComponent instanceof Component comp) {
            String s = comp.getString();
            return s == null ? "" : s;
        }
        return maybeComponent == null ? "" : maybeComponent.toString();
    }

    private static Map<?, ?> asMap(Object obj) {
        return obj instanceof Map<?, ?> map ? map : Map.of();
    }

    private static int invokeInt(Method method, Object target, int fallback) {
        try {
            Object val = method.invoke(target);
            return val instanceof Number n ? n.intValue() : fallback;
        } catch (Throwable ignored) {
            return fallback;
        }
    }

    private static long invokeLong(Method method, Object target, long fallback) {
        try {
            Object val = method.invoke(target);
            return val instanceof Number n ? n.longValue() : fallback;
        } catch (Throwable ignored) {
            return fallback;
        }
    }

    private static float invokeFloat(Method method, Object target, float fallback) {
        try {
            Object val = method.invoke(target);
            if (val instanceof Number n) {
                float f = n.floatValue();
                return Float.isFinite(f) ? f : fallback;
            }
            return fallback;
        } catch (Throwable ignored) {
            return fallback;
        }
    }

    private static boolean invokeBool(Method method, Object target, boolean fallback) {
        try {
            Object val = method.invoke(target);
            return val instanceof Boolean b ? b : fallback;
        } catch (Throwable ignored) {
            return fallback;
        }
    }

    private static final class ReflectiveAdapter implements PuffishUiAdapter {
        private final SessionHandle handle;

        private ReflectiveAdapter(SessionHandle handle) {
            this.handle = handle;
        }

        @Override
        public boolean isEnabled() {
            return PuffishBridge.isEnabled();
        }

        @Override
        public SkillsStateSnapshot readSnapshot(ConstellationMeta meta) {
            return PuffishBridge.readSnapshot(handle, meta);
        }

        @Override
        public boolean requestUnlock(String skillId) {
            return PuffishBridge.requestUnlock(handle, skillId);
        }

        @Override
        public boolean requestReset() {
            return PuffishBridge.requestReset(handle);
        }

        @Override
        public boolean openVanillaFallback() {
            return PuffishBridge.openVanillaFallback(handle);
        }

        @Override
        public void onScreenOpened() {
            PuffishBridge.notifyScreenOpened(handle);
        }

        @Override
        public String categoryId() {
            return handle.categoryId();
        }
    }
}
