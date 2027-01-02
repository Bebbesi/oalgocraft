package com.oalgocraft.client.compat;

import java.lang.ref.Reference;
import java.lang.reflect.Field;
import java.lang.reflect.Method;
import java.lang.reflect.Modifier;
import java.util.Collection;
import java.util.List;
import java.util.Map;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.LevelAccessor;
import net.minecraft.world.level.block.entity.BlockEntity;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.client.event.ClientPlayerNetworkEvent;
import net.neoforged.neoforge.common.NeoForge;
import net.neoforged.neoforge.event.level.LevelEvent;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * Releases static client-side references that other mods keep to a {@code ClientLevel},
 * {@code LocalPlayer}, {@code Entity}, {@code Screen}, or {@code BlockEntity} after disconnecting
 * or unloading a client level.
 *
 * <p>Acts as a belt-and-suspenders safety net alongside mod-specific bytecode patches. Mods that
 * are not installed, classes that fail to link, or fields whose shapes changed (for example,
 * root-cause patches switching a direct reference field to a {@link java.lang.ref.WeakReference})
 * are handled cleanly without throwing.
 *
 * <p>All operations here are pure Java heap releases with zero OpenGL/GLFW calls.
 *
 * <p>Intentionally excluded:
 * <ul>
 *   <li>Veil {@code QuasarParticles.registryAccess} and {@code FlareManager.registryAccess} —
 *       clearing them on disconnect/unload crashes on a second world join with
 *       {@code NoSuchElementException}; Wave 6 already clears them safely on
 *       {@code FreeNativeResourcesEvent}.</li>
 *   <li>KairaVK — skipped by design.</li>
 * </ul>
 */
public final class StaleClientReferences {
    private static final Logger LOGGER = LoggerFactory.getLogger(StaleClientReferences.class);

    /** How to let go of a stale client reference without breaking unrelated mod state. */
    enum Cleanup {
        /**
         * Null a direct reference field, or call {@link Reference#clear()} when the field holds or
         * is declared as a {@link Reference} (such as {@link java.lang.ref.WeakReference}).
         */
        SET_NULL,
        /** Clear a {@link Map} (or {@link Collection}), unwrapping a {@link Reference} if present. */
        CLEAR_MAP,
        /** Clear a {@link Collection} (or {@link Map}), unwrapping a {@link Reference} if present. */
        CLEAR_COLLECTION,
        /**
         * Call {@code setLevel(null)} on a cached {@link BlockEntity} (with reflective fallback),
         * unwrapping a {@link Reference} if present.
         */
        CLEAR_BLOCK_ENTITY_LEVEL,
        /** Invoke a zero-argument static cleanup method (including non-public methods). */
        INVOKE_STATIC
    }

    /**
     * Static member target on another mod's class. For field cleanups, {@code memberName} is a
     * static field name or dot-separated path (e.g. {@code instance.field}); for
     * {@link Cleanup#INVOKE_STATIC}, it is the zero-argument static method name.
     */
    record Target(String className, String memberName, Cleanup cleanup) {
        @Override
        public String toString() {
            return cleanup == Cleanup.INVOKE_STATIC
                    ? className + "." + memberName + "()"
                    : className + "." + memberName;
        }
    }

    static final List<Target> TARGETS = List.of(
            // L-01: Immersive Vehicles (Immersive-Suite) — retains LocalPlayer -> ClientLevel across disconnects.
            new Target("mcinterface261.InterfaceEventsEntityRendering", "mcPlayer", Cleanup.SET_NULL),
            // L-02: Steam 'n' Rails (Create-Suite) — MixinToolboxHandlerClient targets ToolboxHandlerClient,
            // where Sponge Mixin merges @Unique private static railways$conductorForSelectedSlot at runtime.
            new Target("com.simibubi.create.content.equipment.toolbox.ToolboxHandlerClient",
                    "railways$conductorForSelectedSlot", Cleanup.SET_NULL),
            // L-03: Entangled (SuperMartijn642-Suite) — singleton dummy EntangledBlockEntity pins ClientLevel.
            new Target("com.supermartijn642.entangled.EntangledBlockItemModel$1",
                    "entity", Cleanup.CLEAR_BLOCK_ENTITY_LEVEL),
            // L-04: CodeChickenLib & Draconic Evolution (Draconic-Suite) — cached render entities pin ClientLevel.
            new Target("codechicken.lib.gui.modular.elements.GuiEntityRenderer", "entityCache", Cleanup.CLEAR_MAP),
            new Target("com.brandon3055.draconicevolution.items.MobSoul", "renderEntityMap", Cleanup.CLEAR_MAP),
            // L-08: CelesTech (celestech) — static Level caches & active platform scratch list retain ClientLevel.
            new Target("com.crist.celestech.cliente.supernova.RelojCamara", "nivel", Cleanup.SET_NULL),
            new Target("com.crist.celestech.cliente.plataforma.EfectosCohete", "nivelVisto", Cleanup.SET_NULL),
            new Target("com.crist.celestech.cliente.plataforma.EfectosCohete", "ACTIVAS", Cleanup.CLEAR_COLLECTION),
            // L-11: FancyMenu (FancyMenu-Suite) — retains last Screen -> container/LocalPlayer/ClientLevel.
            new Target("de.keksuccino.fancymenu.customization.overlay.CustomizationOverlay",
                    "overlayMenuBarScreen", Cleanup.SET_NULL),
            // L-12: Aeronautics (Create-Suite) — retains ClientSubLevel entries until next tick drains.
            new Target("dev.eriksonn.aeronautics.content.blocks.levitite.LevititeShaderManager",
                    "managers", Cleanup.CLEAR_MAP),
            // L-32: AeroWorks (Create-Suite) — static armed LinkedTypewriterBlockEntity pins ClientLevel.
            new Target("com.mred231.aeroworks.compat.simulated.TypewriterClientBridge",
                    "dissociate", Cleanup.INVOKE_STATIC),
            // L-25: NTGL (Firearms-Suite) — active melee trackers retain LivingEntity -> ClientLevel.
            new Target("com.nukateam.ntgl.client.util.handler.ClientMeleeHandler", "TRACKER_MAP", Cleanup.CLEAR_MAP),
            // L-28: Iron's Spellbooks (IronsSpellbooks-Suite) — unbounded entity-ID synced spell data map.
            new Target("io.redspace.ironsspellbooks.player.ClientMagicData",
                    "playerSyncedDataLookup", Cleanup.CLEAR_MAP),
            // L-32: AE2 Net Analyser (AE2-Suite) — cached ItemStack references retained across disconnects.
            new Target("com.glodblock.github.ae2netanalyser.client.render.NetworkRender",
                    "currentAnalyser", Cleanup.SET_NULL),
            new Target("com.glodblock.github.ae2netanalyser.client.render.ProfileRender",
                    "currentProfiler", Cleanup.SET_NULL));

    private StaleClientReferences() {
    }

    /** Registers disconnect and client level-unload listeners on {@link NeoForge#EVENT_BUS}. */
    public static void register() {
        register(NeoForge.EVENT_BUS);
    }

    static void register(IEventBus eventBus) {
        register(eventBus, () -> releaseAll("logging-out"), () -> releaseAll("client-level-unload"));
    }

    static void register(IEventBus eventBus, Runnable onLogoutAction, Runnable onClientUnloadAction) {
        if (eventBus == null) {
            return;
        }
        eventBus.addListener(ClientPlayerNetworkEvent.LoggingOut.class, event -> {
            if (onLogoutAction != null) {
                onLogoutAction.run();
            }
        });
        eventBus.addListener(LevelEvent.Unload.class, event -> {
            if (event != null && isClientLevel(event.getLevel()) && onClientUnloadAction != null) {
                onClientUnloadAction.run();
            }
        });
    }

    static void onLoggingOut(ClientPlayerNetworkEvent.LoggingOut event) {
        releaseAll("logging-out");
    }

    static void onLevelUnload(LevelEvent.Unload event) {
        if (event == null || !isClientLevel(event.getLevel())) {
            return;
        }
        releaseAll("client-level-unload");
    }

    static boolean isClientLevel(LevelAccessor level) {
        return level != null && level.isClientSide();
    }

    public static void releaseAll(String reason) {
        release(TARGETS, StaleClientReferences.class.getClassLoader(), reason);
    }

    static int release(List<Target> targets) {
        return release(targets, StaleClientReferences.class.getClassLoader(), "test");
    }

    static int release(List<Target> targets, ClassLoader classLoader, String reason) {
        if (targets == null || targets.isEmpty()) {
            return 0;
        }
        ClassLoader loader = classLoader != null ? classLoader : StaleClientReferences.class.getClassLoader();
        String tag = reason != null ? reason : "unknown";
        int released = 0;
        for (Target target : targets) {
            if (target == null) {
                continue;
            }
            try {
                if (releaseTarget(target, loader)) {
                    released++;
                }
            } catch (ClassNotFoundException | NoClassDefFoundError e) {
                LOGGER.debug("[oalgocraft-client] {} is not present ({}), skipping", target, tag);
            } catch (ReflectiveOperationException e) {
                LOGGER.debug("[oalgocraft-client] Could not release {} ({}): {}", target, tag, e.toString());
            } catch (LinkageError | RuntimeException e) {
                LOGGER.debug("[oalgocraft-client] Skipping {} ({}) due to {}", target, tag, e.toString());
            }
        }
        if (released > 0) {
            LOGGER.debug("[oalgocraft-client] Released {} stale client reference(s) on {}", released, tag);
        }
        return released;
    }

    private static boolean releaseTarget(Target target, ClassLoader classLoader) throws ReflectiveOperationException {
        Class<?> owner = Class.forName(target.className(), false, classLoader);
        if (target.cleanup() == Cleanup.INVOKE_STATIC) {
            Method method = findZeroArgStaticMethod(owner, target.memberName());
            method.invoke(null);
            return true;
        }

        String[] path = target.memberName().split("\\.");
        Field field = findField(owner, path[0]);
        if (!Modifier.isStatic(field.getModifiers())) {
            throw new NoSuchFieldException("Field " + owner.getName() + "." + path[0] + " is not static");
        }
        Object holder = null;
        for (int i = 1; i < path.length; i++) {
            holder = unwrapReference(field.get(holder));
            if (holder == null) {
                return false;
            }
            field = findField(holder.getClass(), path[i]);
        }

        return switch (target.cleanup()) {
            case SET_NULL -> clearReferenceOrNullField(field, holder);
            case CLEAR_MAP -> clearMapOrCollection(field.get(holder), true);
            case CLEAR_COLLECTION -> clearMapOrCollection(field.get(holder), false);
            case CLEAR_BLOCK_ENTITY_LEVEL -> clearBlockEntityLevel(field.get(holder));
            case INVOKE_STATIC -> false;
        };
    }

    private static boolean clearReferenceOrNullField(Field field, Object holder) throws IllegalAccessException {
        if (field.getType().isPrimitive()) {
            LOGGER.debug("[oalgocraft-client] Skipping primitive field {}.{}",
                    field.getDeclaringClass().getName(), field.getName());
            return false;
        }
        Object raw = field.get(holder);
        if (Reference.class.isAssignableFrom(field.getType()) || raw instanceof Reference<?>) {
            // Preserve the Reference/WeakReference wrapper so mods calling field.get() never NPE,
            // and so final WeakReference fields work without illegal reflective writes.
            if (raw instanceof Reference<?> ref && ref.get() != null) {
                ref.clear();
                return true;
            }
            return false;
        }
        if (raw == null) {
            return false;
        }
        if (Modifier.isFinal(field.getModifiers())) {
            LOGGER.debug("[oalgocraft-client] Skipping final non-Reference field {}.{}",
                    field.getDeclaringClass().getName(), field.getName());
            return false;
        }
        field.set(holder, null);
        return true;
    }

    private static boolean clearMapOrCollection(Object raw, boolean preferMap) {
        Object value = unwrapReference(raw);
        if (value == null) {
            return false;
        }
        if (preferMap && value instanceof Map<?, ?> map) {
            if (map.isEmpty()) {
                return false;
            }
            map.clear();
            return true;
        }
        if (value instanceof Collection<?> collection) {
            if (collection.isEmpty()) {
                return false;
            }
            collection.clear();
            return true;
        }
        if (value instanceof Map<?, ?> map) {
            if (map.isEmpty()) {
                return false;
            }
            map.clear();
            return true;
        }
        LOGGER.debug("[oalgocraft-client] Unexpected container type {} while clearing", value.getClass().getName());
        return false;
    }

    private static boolean clearBlockEntityLevel(Object raw) throws ReflectiveOperationException {
        Object value = unwrapReference(raw);
        if (value == null) {
            return false;
        }
        if (value instanceof BlockEntity blockEntity) {
            if (blockEntity.getLevel() == null) {
                return false;
            }
            blockEntity.setLevel(null);
            return true;
        }
        Method setLevel = findSetLevelMethod(value.getClass());
        setLevel.invoke(value, new Object[] { null });
        return true;
    }

    private static Object unwrapReference(Object value) {
        return value instanceof Reference<?> ref ? ref.get() : value;
    }

    private static Field findField(Class<?> owner, String name) throws NoSuchFieldException {
        for (Class<?> type = owner; type != null; type = type.getSuperclass()) {
            for (Field field : type.getDeclaredFields()) {
                if (field.getName().equals(name)) {
                    field.setAccessible(true);
                    return field;
                }
            }
        }
        throw new NoSuchFieldException(owner.getName() + "." + name);
    }

    private static Method findZeroArgStaticMethod(Class<?> owner, String name) throws NoSuchMethodException {
        for (Class<?> type = owner; type != null; type = type.getSuperclass()) {
            for (Method method : type.getDeclaredMethods()) {
                if (method.getName().equals(name)
                        && method.getParameterCount() == 0
                        && Modifier.isStatic(method.getModifiers())) {
                    method.setAccessible(true);
                    return method;
                }
            }
        }
        throw new NoSuchMethodException(owner.getName() + "." + name + "()");
    }

    private static Method findSetLevelMethod(Class<?> owner) throws NoSuchMethodException {
        Method fallback = null;
        for (Class<?> type = owner; type != null; type = type.getSuperclass()) {
            for (Method method : type.getDeclaredMethods()) {
                if (!method.getName().equals("setLevel")
                        || method.getParameterCount() != 1
                        || Modifier.isStatic(method.getModifiers())) {
                    continue;
                }
                Class<?> paramType = method.getParameterTypes()[0];
                if (paramType == Level.class) {
                    method.setAccessible(true);
                    return method;
                }
                if (fallback == null && !paramType.isPrimitive()) {
                    fallback = method;
                }
            }
        }
        if (fallback != null) {
            fallback.setAccessible(true);
            return fallback;
        }
        throw new NoSuchMethodException(owner.getName() + ".setLevel(Level)");
    }
}
