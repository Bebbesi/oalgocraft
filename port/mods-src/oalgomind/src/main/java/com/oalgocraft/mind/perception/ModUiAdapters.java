package com.oalgocraft.mind.perception;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonNull;
import com.google.gson.JsonObject;
import com.google.gson.JsonPrimitive;
import com.oalgocraft.mind.api.JsonUtil;
import com.oalgocraft.mind.api.MindContext;
import java.lang.invoke.MethodHandle;
import java.lang.invoke.MethodHandles;
import java.lang.invoke.MethodType;
import java.lang.reflect.Array;
import java.lang.reflect.Field;
import java.lang.reflect.Method;
import java.lang.reflect.Modifier;
import java.util.ArrayList;
import java.util.Collection;
import java.util.Collections;
import java.util.HashMap;
import java.util.IdentityHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Optional;
import java.util.Set;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.TimeUnit;
import java.util.function.Supplier;
import java.util.regex.Pattern;
import net.minecraft.client.Minecraft;
import net.minecraft.client.gui.components.EditBox;
import net.minecraft.client.gui.screens.Screen;
import net.minecraft.client.gui.screens.inventory.AbstractContainerScreen;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.network.chat.Component;
import net.minecraft.resources.Identifier;
import net.minecraft.server.MinecraftServer;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.inventory.AbstractContainerMenu;
import net.minecraft.world.inventory.ContainerData;
import net.minecraft.world.inventory.DataSlot;
import net.minecraft.world.inventory.Slot;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.entity.BlockEntity;
import net.minecraft.world.phys.BlockHitResult;
import net.minecraft.world.phys.HitResult;
import net.neoforged.neoforge.capabilities.Capabilities;
import net.neoforged.neoforge.fluids.FluidStack;
import net.neoforged.neoforge.transfer.ResourceHandler;
import net.neoforged.neoforge.transfer.energy.EnergyHandler;
import net.neoforged.neoforge.transfer.fluid.FluidResource;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * Zero-hard-dependency soft-reflection UI adapters for popular modded GUIs and JEI/FTB Quests.
 *
 * <p>Attaches rich machine/network/overlay state to {@code UiSnapshot.modExtras} and exposes the
 * {@code ui.mod_state} RPC. Contains ZERO compile-time references to any optional mod JAR.
 */
public final class ModUiAdapters {
    private static final Logger LOG = LoggerFactory.getLogger("oalgomind.modui");
    public static final String RPC_MOD_STATE = "ui.mod_state";

    private static final Pattern GENERIC_FIELD_PATTERN = Pattern.compile(
            "(?i)(energy|power|fluid|gas|progress|pressure|heat|temp|speed|rpm|stress|fuel|burn)"
    );

    private static final int DEFAULT_MAX_DEPTH = 2;
    private static final int HARD_MAX_DEPTH = 3;
    private static final int MAX_SUPERCLASS_DEPTH = 5;
    private static final int MAX_FIELDS_PER_SOURCE = 48;
    private static final int MAX_COLLECTION_ITEMS = 16;
    private static final int MAX_DATA_SLOTS = 64;
    private static final int MAX_STRING_LENGTH = 256;
    private static final long CLIENT_CALL_TIMEOUT_MS = 5000L;

    private static final Set<String> BASE_STOP_CLASSES = Set.of(
            "java.lang.Object",
            "net.minecraft.client.gui.components.events.AbstractContainerEventHandler",
            "net.minecraft.client.gui.screens.Screen",
            "net.minecraft.client.gui.screens.inventory.AbstractContainerScreen",
            "net.minecraft.world.inventory.AbstractContainerMenu",
            "net.minecraft.world.level.block.entity.BlockEntity"
    );

    private static final Set<String> SKIP_VALUE_PREFIXES = Set.of(
            "net.minecraft.world.level.Level",
            "net.minecraft.client.multiplayer.ClientLevel",
            "net.minecraft.server.level.ServerLevel",
            "net.minecraft.client.Minecraft",
            "net.minecraft.server.MinecraftServer",
            "net.minecraft.world.entity.Entity",
            "net.minecraft.client.gui.Font",
            "net.minecraft.client.renderer.",
            "com.mojang.blaze3d.",
            "org.slf4j.",
            "org.apache.logging.",
            "java.lang.Thread",
            "java.lang.ClassLoader",
            "java.util.concurrent."
    );

    private static final String[] JEI_INTERNAL_CLASSES = {
            "mezz.jei.common.Internal",
            "mezz.jei.library.startup.JeiStarter"
    };

    private static final Set<String> SAFE_EXACT_GETTERS = Set.of(
            "size", "count", "value", "amount", "capacity", "stored", "energy",
            "pressure", "temperature", "temp", "progress", "speed", "rpm", "stress",
            "volume", "fuel", "burn", "active", "formed", "assembled", "title", "id", "uid"
    );

    private static final String[] PREFERRED_BE_FIELDS = {
            "blockEntity", "tileEntity", "be", "te", "machine", "contentHolder", "target"
    };

    private static final String[] PREFERRED_POS_FIELDS = {
            "pos", "blockPos", "tilePos", "bePos"
    };

    private static final String[] NESTED_PROBE_MEMBERS = {
            "amount", "getAmount", "stored", "getStored", "energy", "getEnergy",
            "capacity", "getCapacity", "max", "maxEnergy", "getMaxEnergyStored", "getEnergyStored",
            "fluid", "getFluid", "fluidStack", "getFluidStack", "gas", "chemical", "getStack",
            "progress", "getProgress", "maxProgress", "getMaxProgress",
            "pressure", "getPressure", "volume", "getVolume", "dangerPressure",
            "temperature", "getTemperature", "temp", "heat",
            "speed", "getSpeed", "rpm", "stress", "fuel", "burnTime",
            "name", "getName", "title", "getTitle", "id", "getId", "uid", "getUid",
            "active", "isActive", "formed", "isFormed", "assembled", "isAssembled", "value", "getValue"
    };

    private static final String[] NESTED_PROBE_KEYS = buildNormalizedKeys(NESTED_PROBE_MEMBERS);

    private static final Set<String> MISSING_CLASSES = ConcurrentHashMap.newKeySet();
    private static final Map<String, Class<?>> FOUND_CLASSES = new ConcurrentHashMap<>();
    private static final Map<String, String> NORMALIZED_KEY_CACHE = new ConcurrentHashMap<>(256);

    private static final ClassValue<ClassMeta> CLASS_META_CACHE = new ClassValue<>() {
        @Override
        protected ClassMeta computeValue(Class<?> cls) {
            return ClassMeta.build(cls);
        }
    };

    private static volatile MethodHandle menuDataSlotsGetter;
    private static volatile Field menuDataSlotsFallbackField;
    private static volatile boolean menuDataSlotsLookupDone;
    private static volatile MethodHandle jeiRuntimeGetter;
    private static volatile boolean jeiRuntimeLookupDone;
    private static volatile ModUiAdapters instance;

    private static final class CapabilitySides {
        static final Direction[] ALL = buildSides();

        private static Direction[] buildSides() {
            Direction[] dirs = Direction.values();
            Direction[] sides = new Direction[dirs.length + 1];
            sides[0] = null;
            System.arraycopy(dirs, 0, sides, 1, dirs.length);
            return sides;
        }
    }

    private static String[] buildNormalizedKeys(String[] members) {
        String[] keys = new String[members.length];
        for (int i = 0; i < members.length; i++) {
            keys[i] = normalizeKeyStatic(members[i]);
        }
        return keys;
    }

    private static String normalizeKeyStatic(String name) {
        if (name.startsWith("get") && name.length() > 3 && Character.isUpperCase(name.charAt(3))) {
            return Character.toLowerCase(name.charAt(3)) + name.substring(4);
        }
        return name;
    }

    /**
     * Constructs and registers this adapter service and {@code ui.mod_state} RPC in {@link MindContext#get()}.
     */
    public ModUiAdapters() {
        this(MindContext.get());
    }

    /**
     * Constructs and registers this adapter service in the given {@link MindContext}.
     */
    public ModUiAdapters(MindContext ctx) {
        if (ctx != null) {
            ctx.registerService(ModUiAdapters.class, this);
            ctx.registerRpc(RPC_MOD_STATE, this::handleModStateRpc);
        }
        instance = this;
    }

    /**
     * Idempotent registration helper for {@code OalgoMindMod} startup.
     */
    public static ModUiAdapters register() {
        return register(MindContext.get());
    }

    /**
     * Idempotent registration helper for a specific {@link MindContext}.
     */
    public static ModUiAdapters register(MindContext ctx) {
        ModUiAdapters existing = ctx.findService(ModUiAdapters.class).orElse(null);
        if (existing != null) {
            ctx.registerRpc(RPC_MOD_STATE, existing::handleModStateRpc);
            instance = existing;
            return existing;
        }
        return new ModUiAdapters(ctx);
    }

    /**
     * Returns the registered singleton instance, creating and registering it if needed.
     */
    public static ModUiAdapters get() {
        ModUiAdapters current = instance;
        if (current != null) {
            return current;
        }
        return register();
    }

    /**
     * RPC handler for {@code ui.mod_state}.
     *
     * <p>Supported params:
     * <ul>
     *   <li>{@code x, y, z} (optional): explicit BlockEntity coordinates</li>
     *   <li>{@code authoritative} (boolean, default false): query integrated server BlockEntity in singleplayer</li>
     *   <li>{@code includeGeneric} (boolean, default true): include DataSlots, ContainerData, regex fields</li>
     *   <li>{@code includeJei} (boolean, default true): include JEI overlay/recipes state</li>
     *   <li>{@code includeCapabilities} (boolean, default true): query NeoForge 26.4 Energy/Fluid block caps</li>
     *   <li>{@code maxDepth} (int, default 2, clamped 1..3): reflection depth bound</li>
     * </ul>
     */
    public JsonObject handleModStateRpc(JsonObject params) {
        final JsonObject p = params != null ? params : new JsonObject();
        final boolean includeGeneric = JsonUtil.getBool(p, "includeGeneric", true);
        final boolean includeJei = JsonUtil.getBool(p, "includeJei", true);
        final boolean includeCapabilities = JsonUtil.getBool(p, "includeCapabilities", true);
        final boolean authoritative = JsonUtil.getBool(p, "authoritative", false);
        final int maxDepth = clamp(JsonUtil.getInt(p, "maxDepth", DEFAULT_MAX_DEPTH), 1, HARD_MAX_DEPTH);
        final BlockPos explicitPos = parseBlockPos(p);

        return runOnClientThread(() -> {
            Minecraft mc = safeMinecraft();
            if (mc == null) {
                return JsonUtil.err("NO_CLIENT", "Minecraft client instance unavailable");
            }
            Screen screen = mc.gui != null ? mc.gui.screen() : null;
            AbstractContainerMenu menu = (screen instanceof AbstractContainerScreen<?> acs) ? acs.getMenu() : null;
            ResolvedBlockEntity resolved = resolveBlockEntity(mc, screen, menu, explicitPos, authoritative);

            JsonObject modExtras = inspectCore(
                    mc,
                    screen,
                    menu,
                    resolved != null ? resolved.be() : null,
                    resolved != null ? resolved.level() : mc.level,
                    resolved != null ? resolved.pos() : null,
                    resolved != null ? resolved.source() : "",
                    includeGeneric,
                    includeJei,
                    includeCapabilities,
                    maxDepth
            );

            JsonObject out = JsonUtil.ok();
            out.addProperty("open", screen != null);
            out.addProperty("screenClass", screen != null ? screen.getClass().getName() : "");
            out.addProperty("menuClass", menu != null ? menu.getClass().getName() : "");
            out.add("detectedMods", modExtras.has("detectedMods")
                    ? modExtras.getAsJsonArray("detectedMods").deepCopy()
                    : new JsonArray());
            out.add("modExtras", modExtras);
            return out;
        });
    }

    /**
     * Inspects the active Minecraft client screen, container menu, and any associated BlockEntity.
     */
    public JsonObject inspectActiveScreen() {
        Minecraft mc = safeMinecraft();
        return mc != null ? inspect(mc) : emptyModExtras();
    }

    /**
     * Inspects the currently open screen/menu/BlockEntity from a {@link Minecraft} instance.
     */
    public JsonObject inspect(Minecraft mc) {
        if (mc == null) {
            return emptyModExtras();
        }
        Screen screen = mc.gui != null ? mc.gui.screen() : null;
        AbstractContainerMenu menu = (screen instanceof AbstractContainerScreen<?> acs) ? acs.getMenu() : null;
        ResolvedBlockEntity resolved = resolveBlockEntity(mc, screen, menu, null, false);
        return inspectCore(
                mc,
                screen,
                menu,
                resolved != null ? resolved.be() : null,
                resolved != null ? resolved.level() : mc.level,
                resolved != null ? resolved.pos() : null,
                resolved != null ? resolved.source() : "",
                true,
                true,
                true,
                DEFAULT_MAX_DEPTH
        );
    }

    /**
     * Inspects the given screen and container menu, attempting to resolve any backing BlockEntity.
     */
    public JsonObject inspect(Screen screen, AbstractContainerMenu menu) {
        Minecraft mc = safeMinecraft();
        ResolvedBlockEntity resolved = resolveBlockEntity(mc, screen, menu, null, false);
        return inspectCore(
                mc,
                screen,
                menu,
                resolved != null ? resolved.be() : null,
                resolved != null ? resolved.level() : (mc != null ? mc.level : null),
                resolved != null ? resolved.pos() : null,
                resolved != null ? resolved.source() : "",
                true,
                true,
                true,
                DEFAULT_MAX_DEPTH
        );
    }

    /**
     * Inspects the given screen, container menu, and explicit BlockEntity.
     */
    public JsonObject inspect(Screen screen, AbstractContainerMenu menu, BlockEntity blockEntity) {
        Minecraft mc = safeMinecraft();
        Level level = blockEntity != null && blockEntity.getLevel() != null
                ? blockEntity.getLevel()
                : (mc != null ? mc.level : null);
        BlockPos pos = blockEntity != null ? safeBlockPos(blockEntity) : null;
        return inspectCore(
                mc,
                screen,
                menu,
                blockEntity,
                level,
                pos,
                blockEntity != null ? "explicit" : "",
                true,
                true,
                true,
                DEFAULT_MAX_DEPTH
        );
    }

    /**
     * Pure reflection entry point accepting arbitrary objects (useful for unit tests without MC bootstrap).
     */
    public JsonObject inspectObjects(Object screen, Object menu, Object blockEntity) {
        return inspectCore(
                null,
                screen,
                menu,
                blockEntity,
                null,
                null,
                blockEntity != null ? "explicit" : "",
                true,
                true,
                false,
                DEFAULT_MAX_DEPTH
        );
    }

    /**
     * Probes JEI overlay/runtime state safely via soft reflection. Returns {@code null} when JEI is absent.
     */
    public JsonObject inspectJeiOverlay() {
        return adaptJei(null, null);
    }

    private JsonObject inspectCore(
            Minecraft mc,
            Object screen,
            Object menu,
            Object blockEntity,
            Level level,
            BlockPos bePos,
            String beSource,
            boolean includeGeneric,
            boolean includeJei,
            boolean includeCapabilities,
            int maxDepth
    ) {
        JsonObject root = new JsonObject();
        Set<String> detectedMods = new LinkedHashSet<>();
        JsonObject adapters = new JsonObject();

        String screenClass = screen != null ? screen.getClass().getName() : "";
        String menuClass = menu != null ? menu.getClass().getName() : "";
        root.addProperty("screenClass", screenClass);
        root.addProperty("menuClass", menuClass);

        if (blockEntity != null) {
            JsonObject beInfo = new JsonObject();
            beInfo.addProperty("class", blockEntity.getClass().getName());
            beInfo.addProperty("source", beSource != null ? beSource : "");
            if (blockEntity instanceof BlockEntity mcBe) {
                try {
                    Identifier key = BuiltInRegistries.BLOCK_ENTITY_TYPE.getKey(mcBe.getType());
                    if (key != null) {
                        beInfo.addProperty("typeId", key.toString());
                    }
                } catch (Throwable ignored) {
                }
            }
            if (bePos != null) {
                beInfo.add("pos", posToJson(bePos));
            }
            root.add("blockEntity", beInfo);
        }

        InspectTarget target = new InspectTarget(screen, menu, blockEntity, clamp(maxDepth, 1, HARD_MAX_DEPTH));

        runAdapter("create", adapters, detectedMods, () -> adaptCreate(target));
        runAdapter("mekanism", adapters, detectedMods, () -> adaptMekanism(target));
        runAdapter("ae2", adapters, detectedMods, () -> adaptAe2(target));
        runAdapter("refinedstorage", adapters, detectedMods, () -> adaptRefinedStorage(target));
        runAdapter("oritech", adapters, detectedMods, () -> adaptOritech(target));
        runAdapter("enderio", adapters, detectedMods, () -> adaptEnderIo(target));
        runAdapter("powah", adapters, detectedMods, () -> adaptPowah(target));
        runAdapter("pneumaticcraft", adapters, detectedMods, () -> adaptPneumaticCraft(target));
        runAdapter("bigreactors", adapters, detectedMods, () -> adaptBigReactors(target));
        runAdapter("immersiveengineering", adapters, detectedMods, () -> adaptImmersiveEngineering(target));
        runAdapter("industrialforegoing", adapters, detectedMods, () -> adaptIndustrialForegoing(target));
        runAdapter("tconstruct", adapters, detectedMods, () -> adaptTinkersConstruct(target));
        runAdapter("ftbquests", adapters, detectedMods, () -> adaptFtbQuests(target));

        if (includeJei) {
            try {
                JsonObject jei = adaptJei(screen, menu);
                if (jei != null && !jei.isEmpty()) {
                    detectedMods.add("jei");
                    root.add("jei", jei);
                }
            } catch (Throwable t) {
                LOG.debug("[oalgomind] JEI adapter failed: {}", t.toString());
            }
        }

        if (!adapters.isEmpty()) {
            root.add("adapters", adapters);
        }

        if (includeGeneric) {
            JsonObject generic = buildGenericFallback(
                    target,
                    mc,
                    level,
                    blockEntity instanceof BlockEntity mcBe ? mcBe : null,
                    bePos,
                    includeCapabilities
            );
            if (!generic.isEmpty()) {
                root.add("generic", generic);
            }
        }

        JsonArray modsArr = new JsonArray();
        for (String mod : detectedMods) {
            modsArr.add(mod);
        }
        root.add("detectedMods", modsArr);
        return root;
    }

    private void runAdapter(
            String modKey,
            JsonObject adapters,
            Set<String> detectedMods,
            Supplier<JsonObject> supplier
    ) {
        try {
            JsonObject result = supplier.get();
            if (result != null && !result.isEmpty()) {
                detectedMods.add(modKey);
                adapters.add(modKey, result);
            }
        } catch (Throwable t) {
            LOG.debug("[oalgomind] Mod adapter '{}' failed safely: {}", modKey, t.toString());
        }
    }

    // -------------------------------------------------------------------------
    // 1. Create (stress/SU, speed/RPM, kinetic network, SchematicTable, Ponder, Filters)
    // -------------------------------------------------------------------------
    private JsonObject adaptCreate(InspectTarget t) {
        if (!t.matchesPackage("simibubi.create", "createmod.ponder", "createmod.catnip")) {
            return null;
        }
        JsonObject out = new JsonObject();

        JsonObject kinetic = new JsonObject();
        collectNamedProps(t.primarySources(), kinetic, t.maxDepth,
                "speed", "getSpeed", "theoreticalSpeed", "getTheoreticalSpeed",
                "generatedSpeed", "getGeneratedSpeed",
                "stress", "lastStressApplied", "calculateStressApplied",
                "stressCapacity", "lastCapacityProvided", "calculateAddedStressCapacity",
                "capacity", "overStressed", "isOverStressed", "overstressed",
                "hasNetwork", "networkDirty", "networkSize", "source", "getSource");
        Object network = firstValue(t.primarySources(), "network", "getNetwork");
        if (network != null) {
            JsonObject netObj = new JsonObject();
            netObj.addProperty("class", network.getClass().getSimpleName());
            collectNamedProps(List.of(network), netObj, Math.max(1, t.maxDepth - 1),
                    "id", "members", "sources", "size", "stress", "capacity", "overStressed",
                    "calculateStress", "calculateCapacity", "getSize");
            if (netObj.size() > 1) {
                kinetic.add("network", netObj);
            }
        }
        putIfNotEmpty(out, "kinetic", kinetic);

        // Schematic table progress / selected file
        if (t.matchesName("schematic", "schematictable")) {
            JsonObject schematic = new JsonObject();
            collectNamedProps(t.allSources(), schematic, t.maxDepth,
                    "renderingFile", "selectedFile", "schematic", "schematicName",
                    "uploading", "isUploading", "uploadingProgress", "progress",
                    "finished", "isFinished", "writing", "printing", "fileName");
            putIfNotEmpty(out, "schematicTable", schematic);
        }

        // Ponder scene title / playback state
        if (t.matchesPackage("ponder") || t.matchesName("ponder")) {
            JsonObject ponder = new JsonObject();
            collectNamedProps(t.allSources(), ponder, t.maxDepth,
                    "activeScene", "getActiveScene", "scene", "title", "getTitle",
                    "id", "getId", "currentTime", "getCurrentTime", "totalTime", "getTotalTime",
                    "paused", "isPaused", "finished", "isFinished", "chapter", "caption");
            Object scene = firstValue(t.allSources(), "activeScene", "getActiveScene", "scene");
            if (scene != null) {
                JsonObject sceneObj = new JsonObject();
                collectNamedProps(List.of(scene), sceneObj, Math.max(1, t.maxDepth - 1),
                        "title", "getTitle", "id", "getId", "currentTime", "totalTime",
                        "getTotalTime", "getCurrentTime", "paused", "isPaused", "caption", "getText");
                putIfNotEmpty(ponder, "activeScene", sceneObj);
            }
            putIfNotEmpty(out, "ponder", ponder);
        }

        // Filter slots / filtering behaviour
        JsonObject filters = new JsonObject();
        collectNamedProps(t.allSources(), filters, t.maxDepth,
                "filter", "getFilter", "filtering", "filterItems", "whitelist", "blacklist",
                "isBlacklist", "respectNBT", "respectDataComponents", "respectData",
                "matchAll", "attributeFilter");
        JsonArray filterSlots = collectFilteredSlots(t.menu, "filter", "ghost");
        if (!filterSlots.isEmpty()) {
            filters.add("slots", filterSlots);
        }
        putIfNotEmpty(out, "filters", filters);

        // Useful machine gauges (boiler/heat/tank/processing)
        JsonObject gauges = new JsonObject();
        collectNamedProps(t.primarySources(), gauges, t.maxDepth,
                "tank", "internalTank", "fluidTank", "boiler", "heatLevel", "heat",
                "processingTime", "timer", "progress", "maxProgress", "fuel", "burnTime",
                "pressure", "steam", "waterLevel", "size");
        putIfNotEmpty(out, "gauges", gauges);

        return out.isEmpty() ? markerObject("create") : out;
    }

    // -------------------------------------------------------------------------
    // 2. Mekanism (energy, fluid/gas/chemical tanks, progress, redstone, side config, security)
    // -------------------------------------------------------------------------
    private JsonObject adaptMekanism(InspectTarget t) {
        if (!t.matchesPackage("mekanism.")) {
            return null;
        }
        JsonObject out = new JsonObject();

        JsonObject energy = new JsonObject();
        collectNamedProps(t.primarySources(), energy, t.maxDepth,
                "energyContainerHandler", "getEnergyContainers", "energyContainer",
                "energy", "getEnergy", "maxEnergy", "getMaxEnergy", "stored", "getStored",
                "capacity", "getCapacity", "energyNeeded", "getEnergyNeeded",
                "energyPerTick", "getEnergyPerTick", "lastEnergyReceived");
        putIfNotEmpty(out, "energy", energy);

        JsonObject tanks = new JsonObject();
        collectNamedProps(t.primarySources(), tanks, t.maxDepth,
                "fluidTank", "getFluidTanks", "fluidTankHandler", "fluidHandler",
                "gasTank", "getGasTanks", "chemicalTank", "getChemicalTanks",
                "chemicalHandler", "infusionTank", "getInfusionTanks",
                "pigmentTank", "getPigmentTanks", "slurryTank", "getSlurryTanks",
                "inputTank", "outputTank", "coolantTank", "steamTank", "fuelTank");
        putIfNotEmpty(out, "tanks", tanks);

        JsonObject progress = new JsonObject();
        collectNamedProps(t.allSources(), progress, t.maxDepth,
                "progress", "getProgress", "getScaledProgress", "recipeProgress",
                "getRecipeProgress", "operatingTicks", "getOperatingTicks",
                "ticksRequired", "getTicksRequired", "active", "getActive",
                "isActive", "efficiency", "getEfficiency");
        putIfNotEmpty(out, "progress", progress);

        JsonObject redstone = new JsonObject();
        collectNamedProps(t.primarySources(), redstone, t.maxDepth,
                "controlType", "getControlType", "redstoneControl", "getRedstone", "redstone");
        putIfNotEmpty(out, "redstoneControl", redstone);

        JsonObject sideConfig = new JsonObject();
        Object configObj = firstValue(t.primarySources(), "configComponent", "getConfig", "sideConfig", "getSideConfig");
        if (configObj != null) {
            sideConfig.addProperty("class", configObj.getClass().getSimpleName());
            collectNamedProps(List.of(configObj), sideConfig, Math.max(1, t.maxDepth - 1),
                    "sideConfig", "configInfo", "config", "ejecting", "isEjecting", "supportsEject");
            JsonElement summarized = safeToJson(configObj, 1, newVisited());
            if (!summarized.isJsonNull()) {
                sideConfig.add("details", summarized);
            }
        }
        putIfNotEmpty(out, "sideConfig", sideConfig);

        JsonObject security = new JsonObject();
        collectNamedProps(t.primarySources(), security, t.maxDepth,
                "securityMode", "getSecurityMode", "securityComponent", "getSecurity",
                "ownerName", "getOwnerName", "ownerUUID", "getOwnerUUID", "locked", "isLocked");
        putIfNotEmpty(out, "security", security);

        return out.isEmpty() ? markerObject("mekanism") : out;
    }

    // -------------------------------------------------------------------------
    // 3. AE2 / ExtendedAE / AdvancedAE
    // -------------------------------------------------------------------------
    private JsonObject adaptAe2(InspectTarget t) {
        if (!t.matchesPackage("appeng.", "com.glodblock.github.extendedae", "net.pedroksl.advanced_ae",
                "de.mari_023.ae2wtlib", "gripe._90.megacells")) {
            return null;
        }
        JsonObject out = new JsonObject();
        String variant = "ae2";
        if (t.matchesPackage("extendedae")) {
            variant = "extendedae";
        } else if (t.matchesPackage("advanced_ae")) {
            variant = "advancedae";
        } else if (t.matchesPackage("megacells")) {
            variant = "megacells";
        } else if (t.matchesPackage("ae2wtlib")) {
            variant = "ae2wtlib";
        }
        out.addProperty("variant", variant);

        JsonObject search = new JsonObject();
        collectNamedProps(t.screenAndMenuSources(), search, 1,
                "searchField", "getSearchField", "searchOut", "searchText", "query",
                "searchMode", "getSearchMode");
        putIfNotEmpty(out, "search", search);

        JsonObject storage = new JsonObject();
        Object repo = firstValue(t.allSources(), "repo", "getRepo", "meStorage", "storage", "getStorage",
                "cachedList", "getCachedList");
        if (repo != null) {
            storage.addProperty("sourceClass", repo.getClass().getSimpleName());
            collectNamedProps(List.of(repo), storage, Math.max(1, t.maxDepth - 1),
                    "list", "getAllEntries", "getView", "view", "entries", "size", "getSize",
                    "itemCount", "storedCount");
        }
        collectNamedProps(t.allSources(), storage, t.maxDepth,
                "storedItems", "totalItems", "usedBytes", "totalBytes", "usedTypes", "totalTypes");
        putIfNotEmpty(out, "storage", storage);

        JsonObject cpus = new JsonObject();
        collectNamedProps(t.allSources(), cpus, t.maxDepth,
                "cpus", "craftingCpus", "getCraftingCpus", "selectedCpu", "getSelectedCpu",
                "cpu", "cpuCount", "activeJob", "busy", "isBusy", "coProcessors", "getCoProcessors",
                "availableStorage", "getAvailableStorage", "remainingItemCount", "elapsedTime");
        putIfNotEmpty(out, "craftingCpus", cpus);

        JsonObject channels = new JsonObject();
        collectNamedProps(t.allSources(), channels, t.maxDepth,
                "usedChannels", "getUsedChannels", "maxChannels", "getMaxChannels",
                "channelCount", "channels", "online", "isOnline", "active", "isActive",
                "powered", "isPowered", "missingChannel");
        putIfNotEmpty(out, "channels", channels);

        JsonObject power = new JsonObject();
        collectNamedProps(t.allSources(), power, t.maxDepth,
                "aePower", "powerUsage", "getPowerUsage", "idlePowerUsage", "getIdlePowerUsage",
                "storedPower", "getAECurrentPower", "maxPower", "getAEMaxPower",
                "channelPowerUsage", "networkPowerUsage", "totalPowerDrain", "energyStored", "maxEnergy");
        putIfNotEmpty(out, "power", power);

        JsonObject settings = new JsonObject();
        collectNamedProps(t.screenAndMenuSources(), settings, 1,
                "sortBy", "getSortBy", "sortOrder", "getSortOrder",
                "viewMode", "getViewMode", "terminalStyle", "getTerminalStyle");
        putIfNotEmpty(out, "terminalSettings", settings);

        return out;
    }

    // -------------------------------------------------------------------------
    // 4. Refined Storage
    // -------------------------------------------------------------------------
    private JsonObject adaptRefinedStorage(InspectTarget t) {
        if (!t.matchesPackage("com.refinedmods.refinedstorage", "refinedstorage")) {
            return null;
        }
        JsonObject out = new JsonObject();

        JsonObject search = new JsonObject();
        collectNamedProps(t.screenAndMenuSources(), search, 1,
                "searchField", "getSearchField", "searchText", "query", "searchBox");
        putIfNotEmpty(out, "search", search);

        JsonObject storage = new JsonObject();
        collectNamedProps(t.allSources(), storage, t.maxDepth,
                "stored", "getStored", "capacity", "getCapacity",
                "diskCount", "disks", "storages", "itemStorage", "fluidStorage",
                "viewList", "resources", "totalStored", "totalCapacity");
        putIfNotEmpty(out, "storage", storage);

        JsonObject energy = new JsonObject();
        collectNamedProps(t.allSources(), energy, t.maxDepth,
                "energyStored", "energyCapacity", "energyUsage", "getEnergyUsage",
                "getEnergyStored", "getEnergyCapacity", "energy", "getEnergy");
        putIfNotEmpty(out, "energy", energy);

        JsonObject settings = new JsonObject();
        collectNamedProps(t.screenAndMenuSources(), settings, 1,
                "sortingType", "sortingDirection", "size", "tabSelected", "redstoneMode",
                "viewType", "searchBoxMode");
        putIfNotEmpty(out, "gridSettings", settings);

        return out.isEmpty() ? markerObject("refinedstorage") : out;
    }

    // -------------------------------------------------------------------------
    // 5. Oritech
    // -------------------------------------------------------------------------
    private JsonObject adaptOritech(InspectTarget t) {
        if (!t.matchesPackage("rearth.oritech", "oritech")) {
            return null;
        }
        JsonObject out = new JsonObject();

        JsonObject energy = new JsonObject();
        collectNamedProps(t.primarySources(), energy, t.maxDepth,
                "energyStorage", "getEnergyStorage", "energy", "amount", "capacity",
                "energyCapacity", "rfPerTick", "maxInsert", "maxExtract");
        putIfNotEmpty(out, "energy", energy);

        JsonObject fluid = new JsonObject();
        collectNamedProps(t.primarySources(), fluid, t.maxDepth,
                "fluidStorage", "getFluidStorage", "inputStorage", "outputStorage",
                "inputTank", "outputTank", "tanks", "fluid");
        putIfNotEmpty(out, "fluid", fluid);

        JsonObject progress = new JsonObject();
        collectNamedProps(t.allSources(), progress, t.maxDepth,
                "progress", "getProgress", "maxProgress", "getMaxProgress",
                "processingTime", "active", "isActive", "enabled", "isEnabled");
        putIfNotEmpty(out, "progress", progress);

        JsonObject addons = new JsonObject();
        collectNamedProps(t.primarySources(), addons, t.maxDepth,
                "connectedAddons", "addonData", "getAddonData", "addonSlots", "addons",
                "speed", "efficiency", "capacityBonus", "energyMultiplier", "quality");
        putIfNotEmpty(out, "addons", addons);

        JsonObject multiblock = new JsonObject();
        collectNamedProps(t.primarySources(), multiblock, t.maxDepth,
                "coreQuality", "getCoreQuality", "assembled", "isAssembled",
                "formed", "isFormed", "core", "usedSlots", "controller");
        putIfNotEmpty(out, "multiblock", multiblock);

        return out.isEmpty() ? markerObject("oritech") : out;
    }

    // -------------------------------------------------------------------------
    // 6. EnderIO
    // -------------------------------------------------------------------------
    private JsonObject adaptEnderIo(InspectTarget t) {
        if (!t.matchesPackage("com.enderio", "enderio")) {
            return null;
        }
        JsonObject out = new JsonObject();

        JsonObject energy = new JsonObject();
        collectNamedProps(t.primarySources(), energy, t.maxDepth,
                "energyStorage", "getEnergyStorage", "getEnergyStored", "getMaxEnergyStored",
                "energy", "energyUsed", "energyPerTick", "maxEnergyUse");
        putIfNotEmpty(out, "energy", energy);

        JsonObject progress = new JsonObject();
        collectNamedProps(t.allSources(), progress, t.maxDepth,
                "progress", "getProgress", "craftingProgress", "getCraftingProgress",
                "maxProgress", "burnTime", "maxBurnTime", "alloyMode", "mode", "getMode",
                "recipe", "isRunning", "running");
        putIfNotEmpty(out, "progress", progress);

        JsonObject ioMode = new JsonObject();
        collectNamedProps(t.primarySources(), ioMode, t.maxDepth,
                "ioConfig", "getIOConfig", "sideConfig", "redstoneControl", "getRedstoneControl",
                "ioMode", "getIoMode");
        putIfNotEmpty(out, "ioMode", ioMode);

        return out.isEmpty() ? markerObject("enderio") : out;
    }

    // -------------------------------------------------------------------------
    // 7. Powah
    // -------------------------------------------------------------------------
    private JsonObject adaptPowah(InspectTarget t) {
        if (!t.matchesPackage("owmii.powah", "powah")) {
            return null;
        }
        JsonObject out = new JsonObject();

        JsonObject energy = new JsonObject();
        collectNamedProps(t.primarySources(), energy, t.maxDepth,
                "energy", "getEnergy", "stored", "getStored", "capacity", "getCapacity",
                "maxExtract", "maxReceive", "generation", "getGeneration",
                "perTick", "genPerTick", "energyPerTick");
        putIfNotEmpty(out, "energy", energy);

        JsonObject buffers = new JsonObject();
        collectNamedProps(t.primarySources(), buffers, t.maxDepth,
                "carbon", "getCarbon", "redstone", "getRedstone",
                "coolant", "getCoolant", "tank", "getTank",
                "heat", "getHeat", "temp", "temperature", "getTemperature",
                "fuel", "solidFuel", "solidCoolant", "nitro", "uraninite");
        putIfNotEmpty(out, "buffers", buffers);

        JsonObject reactor = new JsonObject();
        collectNamedProps(t.primarySources(), reactor, t.maxDepth,
                "running", "isRunning", "built", "isBuilt", "autoMode", "isAutoMode",
                "checkStructure", "active", "isActive", "genPerTick", "burnTime");
        putIfNotEmpty(out, "reactor", reactor);

        return out.isEmpty() ? markerObject("powah") : out;
    }

    // -------------------------------------------------------------------------
    // 8. PneumaticCraft
    // -------------------------------------------------------------------------
    private JsonObject adaptPneumaticCraft(InspectTarget t) {
        if (!t.matchesPackage("me.desht.pneumaticcraft", "pneumaticcraft")) {
            return null;
        }
        JsonObject out = new JsonObject();

        JsonObject pressure = new JsonObject();
        collectNamedProps(t.primarySources(), pressure, t.maxDepth,
                "pressure", "getPressure", "airHandler", "getAirHandler",
                "air", "getAir", "baseVolume", "volume", "getVolume",
                "dangerPressure", "getDangerPressure", "criticalPressure", "getCriticalPressure",
                "maxPressure", "getMaxPressure", "minWorkingPressure");
        Object airHandler = firstValue(t.primarySources(), "airHandler", "getAirHandler");
        if (airHandler != null) {
            JsonObject ah = new JsonObject();
            collectNamedProps(List.of(airHandler), ah, Math.max(1, t.maxDepth - 1),
                    "pressure", "getPressure", "air", "getAir", "volume", "getVolume",
                    "baseVolume", "getBaseVolume", "dangerPressure", "getDangerPressure",
                    "criticalPressure", "getCriticalPressure");
            putIfNotEmpty(pressure, "airHandler", ah);
        }
        putIfNotEmpty(out, "pressure", pressure);

        JsonObject temp = new JsonObject();
        collectNamedProps(t.primarySources(), temp, t.maxDepth,
                "heatExchanger", "getHeatExchanger", "temperature", "getTemperature",
                "temp", "ambientTemperature", "getAmbientTemperature");
        putIfNotEmpty(out, "temperature", temp);

        JsonObject misc = new JsonObject();
        collectNamedProps(t.allSources(), misc, t.maxDepth,
                "progress", "maxProgress", "redstoneMode", "upgrades", "active");
        putIfNotEmpty(out, "status", misc);

        return out.isEmpty() ? markerObject("pneumaticcraft") : out;
    }

    // -------------------------------------------------------------------------
    // 9. BigReactors / ExtremeReactors
    // -------------------------------------------------------------------------
    private JsonObject adaptBigReactors(InspectTarget t) {
        if (!t.matchesPackage("it.zerono.mods.extremereactors", "erogenousbeef.bigreactors",
                "extremereactors", "bigreactors")) {
            return null;
        }
        JsonObject out = new JsonObject();

        JsonObject state = new JsonObject();
        collectNamedProps(t.primarySources(), state, t.maxDepth,
                "assembled", "isAssembled", "isMachineAssembled", "active", "isActive",
                "isActivelyCooled", "activelyCooled", "multiblock", "controller");
        putIfNotEmpty(out, "state", state);

        JsonObject fuel = new JsonObject();
        collectNamedProps(t.primarySources(), fuel, t.maxDepth,
                "fuelAmount", "getFuelAmount", "wasteAmount", "getWasteAmount",
                "fuelCapacity", "getFuelCapacity", "fuelConsumedLastTick", "getFuelConsumedLastTick",
                "fuelReactivity", "getFuelReactivity", "fuelRichness", "getFuelRichness",
                "fuelRodCount", "getFuelRodCount", "controlRodLevel");
        putIfNotEmpty(out, "fuel", fuel);

        JsonObject temp = new JsonObject();
        collectNamedProps(t.primarySources(), temp, t.maxDepth,
                "fuelTemperature", "getFuelTemperature", "casingTemperature", "getCasingTemperature",
                "coreTemperature", "getCoreTemperature", "reactorTemp", "temperature");
        putIfNotEmpty(out, "temperature", temp);

        JsonObject energy = new JsonObject();
        collectNamedProps(t.primarySources(), energy, t.maxDepth,
                "energyGeneratedLastTick", "getEnergyGeneratedLastTick",
                "energyStored", "getEnergyStored", "energyCapacity", "getEnergyCapacity",
                "rfPerTick", "energy");
        putIfNotEmpty(out, "energy", energy);

        JsonObject steam = new JsonObject();
        collectNamedProps(t.primarySources(), steam, t.maxDepth,
                "hotFluidProducedLastTick", "getHotFluidProducedLastTick",
                "coolantAmount", "getCoolantAmount", "steamAmount", "getSteamAmount",
                "rotorSpeed", "getRotorSpeed", "inductorEngaged", "isInductorEngaged",
                "fluidTank", "coolantTank", "vaporTank");
        putIfNotEmpty(out, "steam", steam);

        return out.isEmpty() ? markerObject("bigreactors") : out;
    }

    // -------------------------------------------------------------------------
    // 10. Immersive Engineering
    // -------------------------------------------------------------------------
    private JsonObject adaptImmersiveEngineering(InspectTarget t) {
        if (!t.matchesPackage("blusunrize.immersiveengineering", "immersiveengineering")) {
            return null;
        }
        JsonObject out = new JsonObject();

        JsonObject energy = new JsonObject();
        collectNamedProps(t.primarySources(), energy, t.maxDepth,
                "energyStorage", "getEnergyStorage", "flux", "rf", "stored", "capacity",
                "getEnergyStored", "getMaxEnergyStored");
        putIfNotEmpty(out, "energy", energy);

        JsonObject multiblock = new JsonObject();
        collectNamedProps(t.primarySources(), multiblock, t.maxDepth,
                "formed", "isFormed", "assembled", "isDummy", "offsetToMaster",
                "master", "getMaster", "processQueue", "multiblock");
        putIfNotEmpty(out, "multiblock", multiblock);

        JsonObject fluids = new JsonObject();
        collectNamedProps(t.primarySources(), fluids, t.maxDepth,
                "tanks", "getInternalTanks", "tank", "fluidTank", "inputTank", "outputTank");
        putIfNotEmpty(out, "fluidTanks", fluids);

        JsonObject progress = new JsonObject();
        collectNamedProps(t.allSources(), progress, t.maxDepth,
                "process", "processMax", "progress", "active", "isActive", "energyPerTick");
        putIfNotEmpty(out, "progress", progress);

        return out.isEmpty() ? markerObject("immersiveengineering") : out;
    }

    // -------------------------------------------------------------------------
    // 11. Industrial Foregoing
    // -------------------------------------------------------------------------
    private JsonObject adaptIndustrialForegoing(InspectTarget t) {
        if (!t.matchesPackage("com.buuz135.industrial", "com.hrznstudio.titanium")) {
            return null;
        }
        JsonObject out = new JsonObject();

        JsonObject work = new JsonObject();
        collectNamedProps(t.allSources(), work, t.maxDepth,
                "progressBar", "getProgressBar", "progress", "getProgress",
                "maxProgress", "getMaxProgress", "work", "working", "isWorking", "canWork");
        putIfNotEmpty(out, "work", work);

        JsonObject energy = new JsonObject();
        collectNamedProps(t.primarySources(), energy, t.maxDepth,
                "energyStorage", "getEnergyStorage", "power", "energy",
                "getEnergyStored", "getMaxEnergyStored");
        putIfNotEmpty(out, "energy", energy);

        JsonObject fluid = new JsonObject();
        collectNamedProps(t.primarySources(), fluid, t.maxDepth,
                "tanks", "fluidTank", "getTank", "inputFluid", "outputFluid", "tank");
        putIfNotEmpty(out, "fluid", fluid);

        JsonObject addons = new JsonObject();
        collectNamedProps(t.primarySources(), addons, t.maxDepth,
                "augmentInventory", "addons", "tier", "speed", "efficiency",
                "processing", "range", "getAugmentInventory");
        putIfNotEmpty(out, "addons", addons);

        return out.isEmpty() ? markerObject("industrialforegoing") : out;
    }

    // -------------------------------------------------------------------------
    // 12. Tinkers' Construct
    // -------------------------------------------------------------------------
    private JsonObject adaptTinkersConstruct(InspectTarget t) {
        if (!t.matchesPackage("slimeknights.tconstruct", "tconstruct")) {
            return null;
        }
        JsonObject out = new JsonObject();

        JsonObject fluids = new JsonObject();
        collectNamedProps(t.primarySources(), fluids, t.maxDepth,
                "tank", "getTank", "fluids", "getFluids", "fluidTank", "capacity", "getCapacity");
        putIfNotEmpty(out, "fluids", fluids);

        JsonObject melting = new JsonObject();
        collectNamedProps(t.primarySources(), melting, t.maxDepth,
                "melting", "getMeltingInventory", "meltingInventory",
                "fuel", "getFuelModule", "fuelModule", "fuelInfo",
                "temperature", "getTemperature", "temp", "rate", "maxTime", "time", "heating");
        putIfNotEmpty(out, "melting", melting);

        JsonObject toolStation = new JsonObject();
        collectNamedProps(t.allSources(), toolStation, t.maxDepth,
                "result", "getResult", "preview", "stats", "modifiers",
                "selectedSlot", "toolName", "nameField", "cost", "repair", "pattern");
        putIfNotEmpty(out, "toolStation", toolStation);

        return out.isEmpty() ? markerObject("tconstruct") : out;
    }

    // -------------------------------------------------------------------------
    // 13. JEI (soft reflection on Internal runtime/overlay + RecipesGui fallback)
    // -------------------------------------------------------------------------
    private JsonObject adaptJei(Object screen, Object menu) {
        JsonObject out = new JsonObject();
        Object runtime = findJeiRuntime();

        if (runtime != null) {
            out.addProperty("runtimeAvailable", true);

            // Search filter text
            Object filter = invokeSafeGetter(runtime, "getIngredientFilter");
            if (filter != null) {
                Object text = invokeSafeGetter(filter, "getFilterText");
                if (text != null) {
                    out.addProperty("searchText", truncate(text.toString()));
                }
            }

            // Ingredient list overlay
            Object ingredientOverlay = invokeSafeGetter(runtime, "getIngredientListOverlay");
            if (ingredientOverlay != null) {
                JsonObject overlayObj = new JsonObject();
                collectNamedProps(List.of(ingredientOverlay), overlayObj, 1,
                        "isListDisplayed", "getPageNumber", "getPageCount", "hasKeyboardFocus");
                Object visible = invokeSafeGetter(ingredientOverlay, "getVisibleIngredients");
                if (visible instanceof Collection<?> col) {
                    overlayObj.addProperty("visibleCount", col.size());
                    overlayObj.add("visibleSample", summarizeCollection(col, 1, newVisited()));
                }
                putIfNotEmpty(out, "ingredientOverlay", overlayObj);
            }

            // Bookmark overlay
            Object bookmarkOverlay = invokeSafeGetter(runtime, "getBookmarkOverlay");
            if (bookmarkOverlay != null) {
                JsonObject bmObj = new JsonObject();
                collectNamedProps(List.of(bookmarkOverlay), bmObj, 1,
                        "isListDisplayed", "getPageNumber", "getPageCount");
                Object bookmarkList = invokeSafeGetter(bookmarkOverlay, "getBookmarkList");
                if (bookmarkList != null) {
                    Object items = invokeSafeGetter(bookmarkList, "getElements");
                    if (items == null) {
                        items = invokeSafeGetter(bookmarkList, "getList");
                    }
                    if (items instanceof Collection<?> col) {
                        bmObj.addProperty("bookmarkCount", col.size());
                        bmObj.add("bookmarkSample", summarizeCollection(col, 1, newVisited()));
                    }
                }
                putIfNotEmpty(out, "bookmarkOverlay", bmObj);
            }

            // Recipes GUI (active recipe category + visible page)
            boolean isJeiScreen = screen != null && (
                    screen.getClass().getName().toLowerCase(Locale.ROOT).contains("mezz.jei")
                            || screen.getClass().getSimpleName().toLowerCase(Locale.ROOT).contains("recipesgui"));
            if (isJeiScreen) {
                JsonObject recipesGui = new JsonObject();
                collectJeiRecipeScreenState(screen, recipesGui);
                Object apiRecipesGui = invokeSafeGetter(runtime, "getRecipesGui");
                if (apiRecipesGui != null) {
                    collectNamedProps(List.of(apiRecipesGui), recipesGui, 1,
                            "getParentScreen");
                }
                putIfNotEmpty(out, "recipesGui", recipesGui);
            }
        } else if (screen != null && screen.getClass().getName().toLowerCase(Locale.ROOT).contains("jei")) {
            out.addProperty("runtimeAvailable", false);
            JsonObject recipesGui = new JsonObject();
            collectJeiRecipeScreenState(screen, recipesGui);
            putIfNotEmpty(out, "recipesGui", recipesGui);
        }

        // Also check JEI search EditBox if attached to screen when runtime lookup didn't supply searchText
        if (!out.has("searchText") && screen != null && runtime != null) {
            Object box = firstValue(List.of(screen), "searchField", "jeiSearchField");
            if (box instanceof EditBox eb) {
                out.addProperty("searchText", truncate(eb.getValue()));
            }
        }

        return out.isEmpty() ? null : out;
    }

    private Object findJeiRuntime() {
        if (!jeiRuntimeLookupDone) {
            synchronized (ModUiAdapters.class) {
                if (!jeiRuntimeLookupDone) {
                    MethodHandles.Lookup lookup = MethodHandles.lookup();
                    MethodHandle resolved = null;
                    for (String clsName : JEI_INTERNAL_CLASSES) {
                        Class<?> cls = findOptionalClass(clsName);
                        if (cls == null) {
                            continue;
                        }
                        for (String mName : new String[]{"getJeiRuntime", "getRuntime"}) {
                            try {
                                Method m = cls.getMethod(mName);
                                if (Modifier.isStatic(m.getModifiers()) && m.getParameterCount() == 0) {
                                    resolved = lookup.unreflect(m).asType(MethodType.methodType(Object.class));
                                    break;
                                }
                            } catch (Throwable ignored) {
                            }
                        }
                        if (resolved != null) {
                            break;
                        }
                    }
                    jeiRuntimeGetter = resolved;
                    jeiRuntimeLookupDone = true;
                }
            }
        }
        MethodHandle getter = jeiRuntimeGetter;
        if (getter == null) {
            return null;
        }
        try {
            return getter.invokeExact();
        } catch (Throwable ignored) {
            return null;
        }
    }

    private void collectJeiRecipeScreenState(Object screen, JsonObject out) {
        out.addProperty("screenClass", screen.getClass().getSimpleName());
        Object logic = firstValue(List.of(screen), "logic", "getLogic");
        List<Object> sources = logic != null ? List.of(logic, screen) : List.of(screen);

        Object category = firstValue(sources,
                "getSelectedRecipeCategory", "selectedRecipeCategory",
                "getSelectedCategory", "selectedCategory", "category", "getRecipeCategory");
        if (category != null) {
            JsonObject catObj = new JsonObject();
            Object title = invokeSafeGetter(category, "getTitle");
            if (title != null) {
                catObj.addProperty("title", stringify(title));
            }
            Object recipeType = invokeSafeGetter(category, "getRecipeType");
            if (recipeType != null) {
                Object uid = invokeSafeGetter(recipeType, "getUid");
                if (uid != null) {
                    catObj.addProperty("uid", stringify(uid));
                }
            } else {
                Object uid = invokeSafeGetter(category, "getUid");
                if (uid != null) {
                    catObj.addProperty("uid", stringify(uid));
                }
            }
            putIfNotEmpty(out, "activeCategory", catObj);
        }

        collectNamedProps(sources, out, 1,
                "getPageIndex", "pageIndex", "page", "getPage",
                "getPageCount", "pageCount", "getFilterText", "filterText", "hasMultiplePages");
        Object recipes = firstValue(sources, "getVisibleRecipes", "getRecipes", "recipes");
        if (recipes instanceof Collection<?> col) {
            out.addProperty("visibleRecipeCount", col.size());
        }
    }

    // -------------------------------------------------------------------------
    // 14. FTB Quests (open chapter/quest title, tasks, rewards)
    // -------------------------------------------------------------------------
    private JsonObject adaptFtbQuests(InspectTarget t) {
        if (!t.matchesPackage("dev.ftb.mods.ftbquests", "ftbquests")) {
            return null;
        }
        JsonObject out = new JsonObject();

        Object chapter = firstValue(t.allSources(),
                "selectedChapter", "getSelectedChapter", "chapter", "openChapter");
        if (chapter != null) {
            JsonObject chObj = new JsonObject();
            collectNamedProps(List.of(chapter), chObj, 1,
                    "id", "getId", "title", "getTitle", "subtitle", "getSubtitle", "quests", "getQuests");
            putIfNotEmpty(out, "chapter", chObj);
        }

        Object quest = firstValue(t.allSources(),
                "viewedQuest", "selectedQuest", "getSelectedQuest", "quest", "openQuest");
        if (quest != null) {
            JsonObject qObj = new JsonObject();
            collectNamedProps(List.of(quest), qObj, 1,
                    "id", "getId", "title", "getTitle", "subtitle", "getSubtitle",
                    "description", "getDescription", "isCompleted", "completed", "progress", "getProgress");
            Object tasks = firstValue(List.of(quest), "getTasks", "tasks", "getTasksAsList");
            if (tasks instanceof Collection<?> col) {
                qObj.add("tasks", summarizeFtbEntries(col, false));
            }
            Object rewards = firstValue(List.of(quest), "getRewards", "rewards", "getRewardsAsList");
            if (rewards instanceof Collection<?> col) {
                qObj.add("rewards", summarizeFtbEntries(col, true));
            }
            putIfNotEmpty(out, "quest", qObj);
        }

        JsonObject search = new JsonObject();
        collectNamedProps(t.screenAndMenuSources(), search, 1,
                "searchBox", "search", "searchText", "filter");
        putIfNotEmpty(out, "search", search);

        return out.isEmpty() ? markerObject("ftbquests") : out;
    }

    private JsonArray summarizeFtbEntries(Collection<?> items, boolean isReward) {
        JsonArray arr = new JsonArray();
        int count = 0;
        for (Object item : items) {
            if (item == null || count >= MAX_COLLECTION_ITEMS) {
                break;
            }
            JsonObject o = new JsonObject();
            o.addProperty("class", item.getClass().getSimpleName());
            collectNamedProps(List.of(item), o, 1,
                    isReward
                            ? new String[]{"id", "getId", "title", "getTitle", "item", "getItem",
                            "isClaimed", "claimed", "type", "getType"}
                            : new String[]{"id", "getId", "title", "getTitle", "maxProgress",
                            "getMaxProgress", "progress", "getProgress", "isCompleted", "type", "getType"});
            arr.add(o);
            count++;
        }
        return arr;
    }

    // -------------------------------------------------------------------------
    // Generic fallback: DataSlots, ContainerData, regex field scan, NeoForge 26.4 Caps
    // -------------------------------------------------------------------------
    private JsonObject buildGenericFallback(
            InspectTarget t,
            Minecraft mc,
            Level level,
            BlockEntity mcBe,
            BlockPos bePos,
            boolean includeCapabilities
    ) {
        JsonObject generic = new JsonObject();

        // 1. AbstractContainerMenu.dataSlots
        if (t.menu != null) {
            JsonArray dataSlots = readDataSlots(t.menu);
            if (!dataSlots.isEmpty()) {
                generic.add("dataSlots", dataSlots);
            }
        }

        // 2. ContainerData fields on menu / BlockEntity / screen
        JsonObject containerData = readContainerDataFields(t.allSources());
        putIfNotEmpty(generic, "containerData", containerData);

        // 3. Keyword regex field scan across menu / BlockEntity / screen
        JsonObject matched = new JsonObject();
        scanMatchingFields(t.blockEntity, "be", matched, t.maxDepth);
        scanMatchingFields(t.menu, "menu", matched, t.maxDepth);
        scanMatchingFields(t.screen, "screen", matched, t.maxDepth);
        putIfNotEmpty(generic, "fields", matched);

        // 4. NeoForge 26.4 Transfer API capabilities on resolved BlockEntity
        if (includeCapabilities && level != null && bePos != null) {
            JsonObject caps = probeCapabilities(level, bePos, mcBe);
            putIfNotEmpty(generic, "capabilities", caps);
        }

        return generic;
    }

    private JsonArray readDataSlots(Object menu) {
        JsonArray arr = new JsonArray();
        try {
            Object raw = readMenuDataSlotsRaw(menu);
            if (!(raw instanceof List<?> list)) {
                return arr;
            }
            int limit = Math.min(list.size(), MAX_DATA_SLOTS);
            for (int i = 0; i < limit; i++) {
                Object slot = list.get(i);
                if (slot instanceof DataSlot ds) {
                    arr.add(ds.get());
                } else if (slot != null) {
                    Object val = invokeSafeGetter(slot, "get");
                    if (val instanceof Number n) {
                        arr.add(n.intValue());
                    }
                }
            }
        } catch (Throwable ignored) {
        }
        return arr;
    }

    private Object readMenuDataSlotsRaw(Object menu) {
        if (menu instanceof AbstractContainerMenu) {
            if (!menuDataSlotsLookupDone) {
                synchronized (ModUiAdapters.class) {
                    if (!menuDataSlotsLookupDone) {
                        try {
                            Field f = AbstractContainerMenu.class.getDeclaredField("dataSlots");
                            f.setAccessible(true);
                            menuDataSlotsFallbackField = f;
                            try {
                                menuDataSlotsGetter = MethodHandles.lookup().unreflectGetter(f)
                                        .asType(MethodType.methodType(Object.class, Object.class));
                            } catch (Throwable ignored) {
                                menuDataSlotsGetter = null;
                            }
                        } catch (Throwable ignored) {
                            menuDataSlotsGetter = null;
                            menuDataSlotsFallbackField = null;
                        } finally {
                            menuDataSlotsLookupDone = true;
                        }
                    }
                }
            }
            MethodHandle mh = menuDataSlotsGetter;
            if (mh != null) {
                try {
                    return mh.invokeExact(menu);
                } catch (Throwable ignored) {
                    return null;
                }
            }
            Field f = menuDataSlotsFallbackField;
            if (f != null) {
                try {
                    return f.get(menu);
                } catch (Throwable ignored) {
                    return null;
                }
            }
            return null;
        }
        FieldAccessor acc = ClassMeta.of(menu.getClass()).dataSlotsField;
        return acc != null ? acc.read(menu) : null;
    }

    private JsonObject readContainerDataFields(List<Object> sources) {
        JsonObject out = new JsonObject();
        Set<Object> seen = newVisited();
        for (Object src : sources) {
            if (src == null || !seen.add(src)) {
                continue;
            }
            FieldAccessor[] candidates = ClassMeta.of(src.getClass()).containerDataCandidateFields;
            for (int i = 0; i < candidates.length; i++) {
                FieldAccessor f = candidates[i];
                Object val = f.read(src);
                if (val == null || !seen.add(val)) {
                    continue;
                }
                if (val instanceof ContainerData cd) {
                    JsonArray vals = new JsonArray();
                    try {
                        int count = Math.min(cd.getCount(), MAX_DATA_SLOTS);
                        for (int k = 0; k < count; k++) {
                            vals.add(cd.get(k));
                        }
                        if (!vals.isEmpty()) {
                            out.add(f.name, vals);
                        }
                    } catch (Throwable ignored) {
                    }
                }
            }
        }
        return out;
    }

    private void scanMatchingFields(Object source, String prefix, JsonObject out, int maxDepth) {
        if (source == null || maxDepth <= 0) {
            return;
        }
        FieldAccessor[] matching = ClassMeta.of(source.getClass()).genericMatchingFields;
        if (matching.length == 0) {
            return;
        }
        int added = 0;
        Set<Object> visited = newVisited();
        visited.add(source);
        for (int i = 0; i < matching.length; i++) {
            if (added >= MAX_FIELDS_PER_SOURCE) {
                break;
            }
            FieldAccessor f = matching[i];
            Object val = f.read(source);
            if (val == null) {
                continue;
            }
            JsonElement json = safeToJson(val, maxDepth - 1, visited);
            if (json != null && !json.isJsonNull()) {
                out.add(prefix + "." + f.name, json);
                added++;
            }
        }
    }

    private JsonObject probeCapabilities(Level level, BlockPos pos, BlockEntity be) {
        JsonObject caps = new JsonObject();
        Direction[] sides = CapabilitySides.ALL;

        JsonArray energyArr = new JsonArray();
        Set<Object> seenEnergy = newVisited();
        for (Direction side : sides) {
            try {
                EnergyHandler eh = be != null
                        ? level.getCapability(Capabilities.Energy.BLOCK, pos, be.getBlockState(), be, side)
                        : level.getCapability(Capabilities.Energy.BLOCK, pos, side);
                if (eh != null && seenEnergy.add(eh)) {
                    JsonObject eo = new JsonObject();
                    eo.addProperty("side", side != null ? side.getName() : "none");
                    eo.addProperty("amount", eh.getAmountAsLong());
                    eo.addProperty("capacity", eh.getCapacityAsLong());
                    energyArr.add(eo);
                }
            } catch (Throwable ignored) {
            }
        }
        if (!energyArr.isEmpty()) {
            caps.add("energy", energyArr);
        }

        JsonArray fluidArr = new JsonArray();
        Set<Object> seenFluid = newVisited();
        for (Direction side : sides) {
            try {
                ResourceHandler<FluidResource> fh = be != null
                        ? level.getCapability(Capabilities.Fluid.BLOCK, pos, be.getBlockState(), be, side)
                        : level.getCapability(Capabilities.Fluid.BLOCK, pos, side);
                if (fh != null && seenFluid.add(fh)) {
                    int size = Math.min(fh.size(), MAX_COLLECTION_ITEMS);
                    JsonArray tanks = new JsonArray();
                    for (int i = 0; i < size; i++) {
                        FluidResource res = fh.getResource(i);
                        long amt = fh.getAmountAsLong(i);
                        long cap = fh.getCapacityAsLong(i, res);
                        JsonObject to = new JsonObject();
                        to.addProperty("tank", i);
                        to.addProperty("fluid", fluidResourceId(res));
                        to.addProperty("amount", amt);
                        to.addProperty("capacity", cap);
                        tanks.add(to);
                    }
                    if (!tanks.isEmpty()) {
                        JsonObject fo = new JsonObject();
                        fo.addProperty("side", side != null ? side.getName() : "none");
                        fo.add("tanks", tanks);
                        fluidArr.add(fo);
                    }
                }
            } catch (Throwable ignored) {
            }
        }
        if (!fluidArr.isEmpty()) {
            caps.add("fluids", fluidArr);
        }

        return caps;
    }

    // -------------------------------------------------------------------------
    // BlockEntity resolution (RPC coords -> menu/screen field -> crosshair hitResult)
    // -------------------------------------------------------------------------
    private ResolvedBlockEntity resolveBlockEntity(
            Minecraft mc,
            Object screen,
            Object menu,
            BlockPos explicitPos,
            boolean authoritative
    ) {
        if (explicitPos != null && mc != null) {
            ResolvedBlockEntity explicit = resolveAtPos(mc, explicitPos, authoritative, "rpc_param");
            if (explicit != null) {
                return explicit;
            }
        }

        Object fromMenu = findBlockEntityRef(menu);
        if (fromMenu instanceof BlockEntity be) {
            BlockPos pos = safeBlockPos(be);
            if (authoritative && mc != null && pos != null) {
                ResolvedBlockEntity serverBe = trySingleplayerServerBe(mc, pos, "menu_field_server");
                if (serverBe != null) {
                    return serverBe;
                }
            }
            return new ResolvedBlockEntity(be, be.getLevel() != null ? be.getLevel() : (mc != null ? mc.level : null), pos, "menu_field");
        }

        Object fromScreen = findBlockEntityRef(screen);
        if (fromScreen instanceof BlockEntity be) {
            BlockPos pos = safeBlockPos(be);
            if (authoritative && mc != null && pos != null) {
                ResolvedBlockEntity serverBe = trySingleplayerServerBe(mc, pos, "screen_field_server");
                if (serverBe != null) {
                    return serverBe;
                }
            }
            return new ResolvedBlockEntity(be, be.getLevel() != null ? be.getLevel() : (mc != null ? mc.level : null), pos, "screen_field");
        }

        if (mc != null && menu != null && mc.level != null) {
            BlockPos menuPos = findBlockPosField(menu);
            if (menuPos != null) {
                ResolvedBlockEntity r = resolveAtPos(mc, menuPos, authoritative, "menu_pos");
                if (r != null) {
                    return r;
                }
            }
        }

        if (mc != null && mc.hitResult instanceof BlockHitResult bhr && bhr.getType() == HitResult.Type.BLOCK) {
            ResolvedBlockEntity hit = resolveAtPos(mc, bhr.getBlockPos(), authoritative, "hit_result");
            if (hit != null) {
                return hit;
            }
        }

        return null;
    }

    private ResolvedBlockEntity resolveAtPos(Minecraft mc, BlockPos pos, boolean authoritative, String source) {
        if (authoritative) {
            ResolvedBlockEntity server = trySingleplayerServerBe(mc, pos, source + "_server");
            if (server != null) {
                return server;
            }
        }
        if (mc.level != null) {
            try {
                BlockEntity be = mc.level.getBlockEntity(pos);
                if (be != null) {
                    return new ResolvedBlockEntity(be, mc.level, pos, source);
                }
            } catch (Throwable ignored) {
            }
        }
        return null;
    }

    private ResolvedBlockEntity trySingleplayerServerBe(Minecraft mc, BlockPos pos, String source) {
        try {
            if (!mc.hasSingleplayerServer() || mc.level == null) {
                return null;
            }
            MinecraftServer server = mc.getSingleplayerServer();
            if (server == null) {
                return null;
            }
            ServerLevel sl = server.getLevel(mc.level.dimension());
            if (sl == null) {
                return null;
            }
            BlockEntity be = server.isSameThread()
                    ? sl.getBlockEntity(pos)
                    : server.submit(() -> sl.getBlockEntity(pos)).get(1000L, TimeUnit.MILLISECONDS);
            return be != null ? new ResolvedBlockEntity(be, sl, pos, source) : null;
        } catch (Throwable ignored) {
            return null;
        }
    }

    private Object findBlockEntityRef(Object owner) {
        if (owner == null) {
            return null;
        }
        ClassMeta meta = ClassMeta.of(owner.getClass());
        for (String name : PREFERRED_BE_FIELDS) {
            Object v = meta.resolveMember(owner, name);
            if (v instanceof BlockEntity) {
                return v;
            }
        }
        FieldAccessor[] candidates = meta.blockEntityCandidateFields;
        for (int i = 0; i < candidates.length; i++) {
            Object v = candidates[i].read(owner);
            if (v instanceof BlockEntity) {
                return v;
            }
        }
        return null;
    }

    private BlockPos findBlockPosField(Object owner) {
        ClassMeta meta = ClassMeta.of(owner.getClass());
        for (String name : PREFERRED_POS_FIELDS) {
            Object v = meta.resolveMember(owner, name);
            if (v instanceof BlockPos bp) {
                return bp;
            }
        }
        return null;
    }

    // -------------------------------------------------------------------------
    // Soft-reflection helpers (ClassValue + MethodHandle cached, strictly read-only, bounded depth)
    // -------------------------------------------------------------------------
    private void collectNamedProps(List<Object> sources, JsonObject out, int depth, String... names) {
        if (sources == null || names == null || depth < 0) {
            return;
        }
        Set<Object> visited = newVisited();
        for (String name : names) {
            String key = normalizeKey(name);
            if (out.has(key)) {
                continue;
            }
            for (int i = 0; i < sources.size(); i++) {
                Object src = sources.get(i);
                if (src == null) {
                    continue;
                }
                Object val = resolveMember(src, name);
                if (val == null) {
                    continue;
                }
                JsonElement json = safeToJson(val, depth, visited);
                if (json != null && !json.isJsonNull()) {
                    out.add(key, json);
                    break;
                }
            }
        }
    }

    private Object firstValue(List<Object> sources, String... names) {
        if (sources == null || names == null) {
            return null;
        }
        for (int i = 0; i < sources.size(); i++) {
            Object src = sources.get(i);
            if (src == null) {
                continue;
            }
            ClassMeta meta = ClassMeta.of(src.getClass());
            for (String name : names) {
                Object val = meta.resolveMember(src, name);
                if (val != null) {
                    return val;
                }
            }
        }
        return null;
    }

    private Object resolveMember(Object target, String name) {
        if (target == null || name == null || name.isEmpty()) {
            return null;
        }
        return ClassMeta.of(target.getClass()).resolveMember(target, name);
    }

    private static boolean isSafeGetterName(String name) {
        if (name == null || name.isEmpty()) {
            return false;
        }
        String low = name.toLowerCase(Locale.ROOT);
        // Reject mutating patterns even on get*/is*/has*/calculate* methods
        if (low.contains("orcreate") || low.contains("andset") || low.contains("andincrement")
                || low.contains("anddecrement") || low.contains("andremove") || low.contains("andadd")
                || low.contains("extract") || low.contains("insert") || low.contains("consume")
                || low.contains("drain") || low.contains("clear") || low.contains("delete")
                || low.contains("destroy") || low.contains("drop")) {
            return false;
        }
        // Explicitly read-only accessor prefixes (allows getEnergyPerTick, getOperatingTicks, getSettings, etc.)
        if (name.startsWith("get") || name.startsWith("is") || name.startsWith("has")
                || name.startsWith("calculate")) {
            return true;
        }
        // Allowlisted exact zero-arg read-only method names (e.g., record accessors / tank accessors)
        return SAFE_EXACT_GETTERS.contains(low);
    }

    private Object invokeSafeGetter(Object target, String methodName) {
        if (target == null || methodName == null || methodName.isEmpty()) {
            return null;
        }
        return ClassMeta.of(target.getClass()).invokeSafeGetter(target, methodName);
    }

    /**
     * Returns the number of cached member resolution plans for {@code cls} (package/test inspection helper).
     */
    public static int cachedMemberPlanCountForTest(Class<?> cls) {
        return cls == null ? 0 : ClassMeta.of(cls).memberPlanCache.size();
    }

    private static boolean isJdkInternalName(String name) {
        return name.startsWith("java.") || name.startsWith("jdk.") || name.startsWith("sun.");
    }

    private static boolean shouldSkipClassName(String name) {
        for (String prefix : SKIP_VALUE_PREFIXES) {
            if (name.startsWith(prefix)) {
                return true;
            }
        }
        return false;
    }

    private static boolean canHoldContainerData(Class<?> type) {
        return !type.isPrimitive() && !type.isArray()
                && (ContainerData.class.isAssignableFrom(type)
                || type.isInterface()
                || !Modifier.isFinal(type.getModifiers()));
    }

    private static boolean canHoldBlockEntity(Class<?> type) {
        return !type.isPrimitive() && !type.isArray()
                && (BlockEntity.class.isAssignableFrom(type)
                || type.isAssignableFrom(BlockEntity.class)
                || type.isInterface());
    }

    private static final class FieldAccessor {
        final String name;
        final boolean isStatic;
        final MethodHandle getter;
        final Field fallbackField;

        FieldAccessor(String name, boolean isStatic, MethodHandle getter, Field fallbackField) {
            this.name = name;
            this.isStatic = isStatic;
            this.getter = getter;
            this.fallbackField = fallbackField;
        }

        Object read(Object target) {
            if (getter != null) {
                try {
                    return isStatic ? getter.invokeExact() : getter.invokeExact(target);
                } catch (Throwable ignored) {
                    return null;
                }
            }
            if (fallbackField != null) {
                try {
                    return fallbackField.get(isStatic ? null : target);
                } catch (Throwable ignored) {
                    return null;
                }
            }
            return null;
        }
    }

    private static final class MethodAccessor {
        final MethodHandle handle;
        final Method fallbackMethod;

        MethodAccessor(MethodHandle handle, Method fallbackMethod) {
            this.handle = handle;
            this.fallbackMethod = fallbackMethod;
        }

        Object invoke(Object target) {
            if (handle != null) {
                try {
                    return handle.invokeExact(target);
                } catch (Throwable ignored) {
                    return null;
                }
            }
            if (fallbackMethod != null) {
                try {
                    return fallbackMethod.invoke(target);
                } catch (Throwable ignored) {
                    return null;
                }
            }
            return null;
        }
    }

    private static final class MemberPlan {
        static final MemberPlan EMPTY = new MemberPlan(null, null, null, null);

        final FieldAccessor field;
        final MethodAccessor exactGetter;
        final MethodAccessor getGetter;
        final MethodAccessor isGetter;

        MemberPlan(FieldAccessor field, MethodAccessor exactGetter,
                   MethodAccessor getGetter, MethodAccessor isGetter) {
            this.field = field;
            this.exactGetter = exactGetter;
            this.getGetter = getGetter;
            this.isGetter = isGetter;
        }

        Object read(Object target) {
            if (field != null) {
                Object v = field.read(target);
                if (v != null) {
                    return v;
                }
            }
            if (exactGetter != null) {
                Object v = exactGetter.invoke(target);
                if (v != null) {
                    return v;
                }
            }
            if (getGetter != null) {
                Object v = getGetter.invoke(target);
                if (v != null) {
                    return v;
                }
            }
            if (isGetter != null) {
                return isGetter.invoke(target);
            }
            return null;
        }
    }

    private static final class ClassMeta {
        final String hierarchyNamesLower;
        final boolean skipValueType;
        final boolean jdkInternal;
        final Map<String, FieldAccessor> fieldsByName;
        final Map<String, MethodAccessor> safeGettersByName;
        final FieldAccessor[] genericMatchingFields;
        final FieldAccessor[] containerDataCandidateFields;
        final FieldAccessor[] blockEntityCandidateFields;
        final FieldAccessor dataSlotsField;
        final ConcurrentHashMap<String, MemberPlan> memberPlanCache = new ConcurrentHashMap<>(32);

        private ClassMeta(
                String hierarchyNamesLower,
                boolean skipValueType,
                boolean jdkInternal,
                Map<String, FieldAccessor> fieldsByName,
                Map<String, MethodAccessor> safeGettersByName,
                FieldAccessor[] genericMatchingFields,
                FieldAccessor[] containerDataCandidateFields,
                FieldAccessor[] blockEntityCandidateFields
        ) {
            this.hierarchyNamesLower = hierarchyNamesLower;
            this.skipValueType = skipValueType;
            this.jdkInternal = jdkInternal;
            this.fieldsByName = fieldsByName;
            this.safeGettersByName = safeGettersByName;
            this.genericMatchingFields = genericMatchingFields;
            this.containerDataCandidateFields = containerDataCandidateFields;
            this.blockEntityCandidateFields = blockEntityCandidateFields;
            this.dataSlotsField = fieldsByName.get("dataSlots");
        }

        static ClassMeta of(Class<?> cls) {
            return CLASS_META_CACHE.get(cls);
        }

        static ClassMeta build(Class<?> cls) {
            String clsName = cls.getName();
            boolean skipVal = shouldSkipClassName(clsName);
            boolean jdkInt = isJdkInternalName(clsName);

            StringBuilder hierarchySb = new StringBuilder(128);
            Map<String, FieldAccessor> fieldsMap = new HashMap<>(32);
            Map<String, MethodAccessor> gettersMap = new HashMap<>(32);
            List<FieldAccessor> genericList = new ArrayList<>();
            List<FieldAccessor> containerDataList = new ArrayList<>();
            List<FieldAccessor> beCandidateList = new ArrayList<>();

            MethodHandles.Lookup lookup = MethodHandles.lookup();
            Class<?> cur = cls;
            int depth = 0;
            while (cur != null && depth < MAX_SUPERCLASS_DEPTH && !BASE_STOP_CLASSES.contains(cur.getName())) {
                String curName = cur.getName();
                hierarchySb.append(curName).append('|');
                if (curName.startsWith("java.") || curName.startsWith("jdk.")) {
                    break;
                }
                boolean ownerIsJdk = isJdkInternalName(curName);
                try {
                    for (Field f : cur.getDeclaredFields()) {
                        String fname = f.getName();
                        int mods = f.getModifiers();
                        boolean isStatic = Modifier.isStatic(mods);
                        FieldAccessor accessor = prepareField(lookup, f, fname, isStatic, ownerIsJdk);
                        if (accessor == null) {
                            continue;
                        }
                        fieldsMap.putIfAbsent(fname, accessor);
                        if (!isStatic) {
                            if (!Modifier.isTransient(mods) && GENERIC_FIELD_PATTERN.matcher(fname).find()) {
                                genericList.add(accessor);
                            }
                            Class<?> ft = f.getType();
                            if (canHoldContainerData(ft)) {
                                containerDataList.add(accessor);
                            }
                            if (canHoldBlockEntity(ft)) {
                                beCandidateList.add(accessor);
                            }
                        }
                    }
                } catch (Throwable ignored) {
                }
                if (!jdkInt) {
                    try {
                        for (Method m : cur.getDeclaredMethods()) {
                            if (m.getParameterCount() != 0 || Modifier.isStatic(m.getModifiers())
                                    || m.getReturnType() == Void.TYPE) {
                                continue;
                            }
                            String mname = m.getName();
                            if (gettersMap.containsKey(mname) || !isSafeGetterName(mname)) {
                                continue;
                            }
                            MethodAccessor ma = prepareMethod(lookup, m, ownerIsJdk);
                            if (ma != null) {
                                gettersMap.put(mname, ma);
                            }
                        }
                    } catch (Throwable ignored) {
                    }
                }
                cur = cur.getSuperclass();
                depth++;
            }

            return new ClassMeta(
                    hierarchySb.toString().toLowerCase(Locale.ROOT),
                    skipVal,
                    jdkInt,
                    fieldsMap,
                    gettersMap,
                    genericList.toArray(new FieldAccessor[0]),
                    containerDataList.toArray(new FieldAccessor[0]),
                    beCandidateList.toArray(new FieldAccessor[0])
            );
        }

        private static FieldAccessor prepareField(MethodHandles.Lookup lookup, Field f,
                                                  String name, boolean isStatic, boolean ownerIsJdk) {
            try {
                boolean pub = Modifier.isPublic(f.getModifiers())
                        && Modifier.isPublic(f.getDeclaringClass().getModifiers());
                if (!pub) {
                    if (ownerIsJdk) {
                        return null;
                    }
                    f.setAccessible(true);
                }
                MethodHandle mh = null;
                Field fb = null;
                try {
                    MethodHandle raw = lookup.unreflectGetter(f);
                    mh = isStatic
                            ? raw.asType(MethodType.methodType(Object.class))
                            : raw.asType(MethodType.methodType(Object.class, Object.class));
                } catch (Throwable ignored) {
                    fb = f;
                }
                return new FieldAccessor(name, isStatic, mh, fb);
            } catch (Throwable ignored) {
                return null;
            }
        }

        private static MethodAccessor prepareMethod(MethodHandles.Lookup lookup, Method m, boolean ownerIsJdk) {
            try {
                boolean pub = Modifier.isPublic(m.getModifiers())
                        && Modifier.isPublic(m.getDeclaringClass().getModifiers());
                if (!pub) {
                    if (ownerIsJdk) {
                        return null;
                    }
                    m.setAccessible(true);
                }
                MethodHandle mh = null;
                Method fb = null;
                try {
                    mh = lookup.unreflect(m).asType(MethodType.methodType(Object.class, Object.class));
                } catch (Throwable ignored) {
                    fb = m;
                }
                return new MethodAccessor(mh, fb);
            } catch (Throwable ignored) {
                return null;
            }
        }

        Object invokeSafeGetter(Object target, String methodName) {
            if (jdkInternal) {
                return null;
            }
            MethodAccessor ma = safeGettersByName.get(methodName);
            return ma != null ? ma.invoke(target) : null;
        }

        Object resolveMember(Object target, String name) {
            MemberPlan plan = memberPlanCache.get(name);
            if (plan == null) {
                plan = buildMemberPlan(name);
                if (memberPlanCache.size() < 512) {
                    memberPlanCache.putIfAbsent(name, plan);
                }
            }
            return plan == MemberPlan.EMPTY ? null : plan.read(target);
        }

        private MemberPlan buildMemberPlan(String name) {
            FieldAccessor field = fieldsByName.get(name);
            MethodAccessor exact = jdkInternal ? null : safeGettersByName.get(name);
            MethodAccessor getAcc = null;
            MethodAccessor isAcc = null;
            if (!jdkInternal && !name.startsWith("get") && !name.startsWith("is") && !name.startsWith("has")) {
                String cap = Character.toUpperCase(name.charAt(0)) + name.substring(1);
                getAcc = safeGettersByName.get("get" + cap);
                isAcc = safeGettersByName.get("is" + cap);
            }
            if (field == null && exact == null && getAcc == null && isAcc == null) {
                return MemberPlan.EMPTY;
            }
            return new MemberPlan(field, exact, getAcc, isAcc);
        }
    }

    private Class<?> findOptionalClass(String fqcn) {
        if (MISSING_CLASSES.contains(fqcn)) {
            return null;
        }
        Class<?> cached = FOUND_CLASSES.get(fqcn);
        if (cached != null) {
            return cached;
        }
        try {
            ClassLoader cl = ModUiAdapters.class.getClassLoader();
            Class<?> cls = Class.forName(fqcn, false, cl);
            FOUND_CLASSES.put(fqcn, cls);
            return cls;
        } catch (Throwable ignored) {
            MISSING_CLASSES.add(fqcn);
            return null;
        }
    }

    private JsonArray collectFilteredSlots(Object menu, String... classHints) {
        JsonArray arr = new JsonArray();
        if (!(menu instanceof AbstractContainerMenu mcMenu)) {
            return arr;
        }
        try {
            int count = 0;
            for (Slot slot : mcMenu.slots) {
                if (count >= MAX_COLLECTION_ITEMS) {
                    break;
                }
                String clsLow = slot.getClass().getName().toLowerCase(Locale.ROOT);
                boolean matched = false;
                for (String hint : classHints) {
                    if (clsLow.contains(hint)) {
                        matched = true;
                        break;
                    }
                }
                if (!matched) {
                    continue;
                }
                JsonObject so = new JsonObject();
                so.addProperty("index", slot.index);
                so.addProperty("slotClass", slot.getClass().getSimpleName());
                so.add("item", itemStackToJson(slot.getItem()));
                arr.add(so);
                count++;
            }
        } catch (Throwable ignored) {
        }
        return arr;
    }

    // -------------------------------------------------------------------------
    // Safe bounded value -> JSON serializer
    // -------------------------------------------------------------------------
    private JsonElement safeToJson(Object val, int depth, Set<Object> visited) {
        if (val == null) {
            return JsonNull.INSTANCE;
        }
        if (val instanceof JsonElement je) {
            return je;
        }
        if (val instanceof Boolean b) {
            return new JsonPrimitive(b);
        }
        if (val instanceof Number n) {
            double d = n.doubleValue();
            if (!Double.isFinite(d)) {
                return JsonNull.INSTANCE;
            }
            if (n instanceof Integer || n instanceof Long || n instanceof Short || n instanceof Byte) {
                return new JsonPrimitive(n.longValue());
            }
            return new JsonPrimitive(n.doubleValue());
        }
        if (val instanceof Character c) {
            return new JsonPrimitive(String.valueOf(c));
        }
        if (val instanceof CharSequence cs) {
            return new JsonPrimitive(truncate(cs.toString()));
        }
        if (val instanceof Enum<?> e) {
            return new JsonPrimitive(e.name());
        }
        if (val instanceof Optional<?> opt) {
            return opt.isPresent() ? safeToJson(opt.get(), depth, visited) : JsonNull.INSTANCE;
        }
        if (shouldSkipType(val.getClass())) {
            return JsonNull.INSTANCE;
        }
        if (val instanceof Component comp) {
            try {
                return new JsonPrimitive(truncate(comp.getString()));
            } catch (Throwable ignored) {
                return JsonNull.INSTANCE;
            }
        }
        if (val instanceof Identifier id) {
            return new JsonPrimitive(id.toString());
        }
        if (val instanceof BlockPos bp) {
            return posToJson(bp);
        }
        if (val instanceof ItemStack stack) {
            return itemStackToJson(stack);
        }
        if (val instanceof FluidStack fs) {
            return fluidStackToJson(fs);
        }
        if (val instanceof FluidResource fr) {
            JsonObject o = new JsonObject();
            o.addProperty("fluid", fluidResourceId(fr));
            return o;
        }
        if (val instanceof EditBox eb) {
            try {
                return new JsonPrimitive(truncate(eb.getValue()));
            } catch (Throwable ignored) {
                return JsonNull.INSTANCE;
            }
        }
        if (val instanceof BlockEntity be) {
            JsonObject o = new JsonObject();
            o.addProperty("class", be.getClass().getSimpleName());
            BlockPos bp = safeBlockPos(be);
            if (bp != null) {
                o.add("pos", posToJson(bp));
            }
            return o;
        }

        if (!visited.add(val)) {
            return JsonNull.INSTANCE;
        }

        if (val instanceof Collection<?> col) {
            return summarizeCollection(col, depth, visited);
        }
        if (val.getClass().isArray()) {
            return summarizeArray(val, depth, visited);
        }
        if (val instanceof Map<?, ?> map) {
            JsonObject o = new JsonObject();
            int n = 0;
            for (Map.Entry<?, ?> e : map.entrySet()) {
                if (n >= MAX_COLLECTION_ITEMS) {
                    break;
                }
                if (e.getKey() == null) {
                    continue;
                }
                JsonElement v = safeToJson(e.getValue(), depth - 1, visited);
                if (v != null && !v.isJsonNull()) {
                    o.add(truncate(String.valueOf(e.getKey())), v);
                    n++;
                }
            }
            return o;
        }

        if (depth <= 0) {
            return new JsonPrimitive(val.getClass().getSimpleName());
        }

        // Summarize nested gauge/tank/energy/container objects via cached ClassMeta getters + fields
        JsonObject nested = new JsonObject();
        ClassMeta valMeta = ClassMeta.of(val.getClass());
        for (int i = 0; i < NESTED_PROBE_MEMBERS.length; i++) {
            if (nested.size() >= MAX_COLLECTION_ITEMS) {
                break;
            }
            Object child = valMeta.resolveMember(val, NESTED_PROBE_MEMBERS[i]);
            if (child == null || child == val) {
                continue;
            }
            JsonElement je = safeToJson(child, depth - 1, visited);
            if (je != null && !je.isJsonNull()) {
                nested.add(NESTED_PROBE_KEYS[i], je);
            }
        }
        return nested.isEmpty() ? JsonNull.INSTANCE : nested;
    }

    private JsonArray summarizeCollection(Collection<?> col, int depth, Set<Object> visited) {
        JsonArray arr = new JsonArray();
        if (depth < 0) {
            return arr;
        }
        int count = 0;
        for (Object item : col) {
            if (count >= MAX_COLLECTION_ITEMS) {
                break;
            }
            JsonElement je = safeToJson(item, Math.max(0, depth - 1), visited);
            if (je != null && !je.isJsonNull()) {
                arr.add(je);
                count++;
            }
        }
        return arr;
    }

    private JsonArray summarizeArray(Object array, int depth, Set<Object> visited) {
        JsonArray arr = new JsonArray();
        if (depth < 0) {
            return arr;
        }
        int len = Math.min(Array.getLength(array), MAX_COLLECTION_ITEMS);
        for (int i = 0; i < len; i++) {
            Object item = Array.get(array, i);
            JsonElement je = safeToJson(item, Math.max(0, depth - 1), visited);
            if (je != null && !je.isJsonNull()) {
                arr.add(je);
            }
        }
        return arr;
    }

    private JsonObject itemStackToJson(ItemStack stack) {
        JsonObject o = new JsonObject();
        try {
            if (stack == null || stack.isEmpty()) {
                o.addProperty("empty", true);
                return o;
            }
            Identifier id = BuiltInRegistries.ITEM.getKey(stack.getItem());
            o.addProperty("id", id != null ? id.toString() : "unknown");
            o.addProperty("count", stack.getCount());
            o.addProperty("name", truncate(stack.getHoverName().getString()));
        } catch (Throwable ignored) {
            o.addProperty("error", true);
        }
        return o;
    }

    private JsonObject fluidStackToJson(FluidStack fs) {
        JsonObject o = new JsonObject();
        try {
            if (fs == null || fs.isEmpty()) {
                o.addProperty("empty", true);
                return o;
            }
            Identifier id = BuiltInRegistries.FLUID.getKey(fs.getFluid());
            o.addProperty("fluid", id != null ? id.toString() : "unknown");
            o.addProperty("amount", fs.getAmount());
            o.addProperty("name", truncate(fs.getHoverName().getString()));
        } catch (Throwable ignored) {
            o.addProperty("error", true);
        }
        return o;
    }

    private String fluidResourceId(FluidResource res) {
        if (res == null || res.isEmpty()) {
            return "minecraft:empty";
        }
        try {
            Identifier id = BuiltInRegistries.FLUID.getKey(res.getFluid());
            return id != null ? id.toString() : "unknown";
        } catch (Throwable ignored) {
            return "unknown";
        }
    }

    private boolean shouldSkipType(Class<?> cls) {
        return ClassMeta.of(cls).skipValueType;
    }

    private String stringify(Object obj) {
        if (obj == null) {
            return "";
        }
        if (obj instanceof Component c) {
            try {
                return truncate(c.getString());
            } catch (Throwable ignored) {
                return "";
            }
        }
        return truncate(String.valueOf(obj));
    }

    private String normalizeKey(String name) {
        if (!name.startsWith("get") || name.length() <= 3 || !Character.isUpperCase(name.charAt(3))) {
            return name;
        }
        String cached = NORMALIZED_KEY_CACHE.get(name);
        if (cached != null) {
            return cached;
        }
        String normalized = normalizeKeyStatic(name);
        if (NORMALIZED_KEY_CACHE.size() < 512) {
            NORMALIZED_KEY_CACHE.putIfAbsent(name, normalized);
        }
        return normalized;
    }

    private JsonObject markerObject(String mod) {
        JsonObject o = new JsonObject();
        o.addProperty("detected", true);
        o.addProperty("mod", mod);
        return o;
    }

    private void putIfNotEmpty(JsonObject parent, String key, JsonObject child) {
        if (child != null && !child.isEmpty()) {
            parent.add(key, child);
        }
    }

    private JsonObject emptyModExtras() {
        JsonObject o = new JsonObject();
        o.add("detectedMods", new JsonArray());
        return o;
    }

    private JsonObject posToJson(BlockPos pos) {
        JsonObject o = new JsonObject();
        o.addProperty("x", pos.getX());
        o.addProperty("y", pos.getY());
        o.addProperty("z", pos.getZ());
        return o;
    }

    private BlockPos parseBlockPos(JsonObject p) {
        if (p != null && p.has("x") && p.has("y") && p.has("z")) {
            return new BlockPos(
                    JsonUtil.getInt(p, "x", 0),
                    JsonUtil.getInt(p, "y", 0),
                    JsonUtil.getInt(p, "z", 0)
            );
        }
        return null;
    }

    private BlockPos safeBlockPos(BlockEntity be) {
        try {
            return be.getBlockPos();
        } catch (Throwable ignored) {
            return null;
        }
    }

    private Minecraft safeMinecraft() {
        try {
            return Minecraft.getInstance();
        } catch (Throwable ignored) {
            return null;
        }
    }

    private JsonObject runOnClientThread(Supplier<JsonObject> supplier) {
        Minecraft mc = safeMinecraft();
        if (mc == null) {
            return JsonUtil.err("NO_CLIENT", "Minecraft client instance unavailable");
        }
        try {
            if (mc.isSameThread()) {
                return supplier.get();
            }
            return mc.submit(supplier).get(CLIENT_CALL_TIMEOUT_MS, TimeUnit.MILLISECONDS);
        } catch (Throwable t) {
            return JsonUtil.err("CLIENT_THREAD_ERROR", t.getClass().getSimpleName() + ": " + t.getMessage());
        }
    }

    private Set<Object> newVisited() {
        return Collections.newSetFromMap(new IdentityHashMap<>());
    }

    private String truncate(String s) {
        if (s == null) {
            return "";
        }
        return s.length() <= MAX_STRING_LENGTH ? s : s.substring(0, MAX_STRING_LENGTH) + "...";
    }

    private int clamp(int val, int min, int max) {
        return Math.max(min, Math.min(max, val));
    }

    private record ResolvedBlockEntity(BlockEntity be, Level level, BlockPos pos, String source) {
    }

    private static final class InspectTarget {
        final Object screen;
        final Object menu;
        final Object blockEntity;
        final int maxDepth;
        private final String screenHierarchyLower;
        private final String menuHierarchyLower;
        private final String beHierarchyLower;

        InspectTarget(Object screen, Object menu, Object blockEntity, int maxDepth) {
            this.screen = screen;
            this.menu = menu;
            this.blockEntity = blockEntity;
            this.maxDepth = maxDepth;
            this.screenHierarchyLower = screen != null ? ClassMeta.of(screen.getClass()).hierarchyNamesLower : "";
            this.menuHierarchyLower = menu != null ? ClassMeta.of(menu.getClass()).hierarchyNamesLower : "";
            this.beHierarchyLower = blockEntity != null ? ClassMeta.of(blockEntity.getClass()).hierarchyNamesLower : "";
        }

        boolean matchesPackage(String... needles) {
            for (String n : needles) {
                if (screenHierarchyLower.contains(n)
                        || menuHierarchyLower.contains(n)
                        || beHierarchyLower.contains(n)) {
                    return true;
                }
            }
            return false;
        }

        boolean matchesName(String... needles) {
            return matchesPackage(needles);
        }

        private List<Object> cachedPrimarySources;
        private List<Object> cachedScreenAndMenuSources;
        private List<Object> cachedAllSources;

        List<Object> primarySources() {
            if (cachedPrimarySources == null) {
                List<Object> list = new ArrayList<>(3);
                if (blockEntity != null) list.add(blockEntity);
                if (menu != null) list.add(menu);
                if (screen != null) list.add(screen);
                cachedPrimarySources = list;
            }
            return cachedPrimarySources;
        }

        List<Object> screenAndMenuSources() {
            if (cachedScreenAndMenuSources == null) {
                List<Object> list = new ArrayList<>(2);
                if (screen != null) list.add(screen);
                if (menu != null) list.add(menu);
                cachedScreenAndMenuSources = list;
            }
            return cachedScreenAndMenuSources;
        }

        List<Object> allSources() {
            if (cachedAllSources == null) {
                List<Object> list = new ArrayList<>(3);
                if (screen != null) list.add(screen);
                if (menu != null) list.add(menu);
                if (blockEntity != null) list.add(blockEntity);
                cachedAllSources = list;
            }
            return cachedAllSources;
        }
    }
}
