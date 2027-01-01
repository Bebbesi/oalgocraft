package com.oalgocraft.mind.bridge;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import com.oalgocraft.mind.api.JsonUtil;
import com.oalgocraft.mind.api.MindContext;
import com.oalgocraft.mind.api.RpcHandler;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import java.util.Optional;
import java.util.Set;
import java.util.TreeMap;
import java.util.TreeSet;
import java.util.concurrent.ConcurrentSkipListMap;
import java.util.concurrent.atomic.AtomicReference;
import java.util.function.Function;
import java.util.function.Supplier;

/**
 * Centralized RPC meta-registration and dynamic discovery catalog for OalgoMind.
 *
 * <p>Registers only core meta RPCs ({@code ping}, {@code rpc.methods}, {@code rpc.stats},
 * {@code rpc.catalog}, {@code session.info}, {@code events.recent}) without ever overwriting an
 * existing handler registered by a real subsystem. Documents the full 60+ RPC namespace contract
 * across all subsystems so {@code /console} and the MCP server can discover capabilities at runtime.
 */
public final class CommandRegistry {
    public static final String MOD_ID = "oalgomind";
    public static final String MOD_VERSION = "1.0.0-mc26.4";
    public static final String MC_VERSION = "26.4";

    private final MindContext context;
    private final JsonRpcDispatcher dispatcher;
    private final long startedAtMs = System.currentTimeMillis();
    private final Object registerLock = new Object();

    private final ConcurrentSkipListMap<String, MethodDescriptor> catalog = new ConcurrentSkipListMap<>();
    private final AtomicReference<Supplier<JsonObject>> sessionInfoSupplier = new AtomicReference<>();
    private final AtomicReference<Function<JsonObject, JsonObject>> eventsFallbackSupplier = new AtomicReference<>();

    public CommandRegistry() {
        this(MindContext.get());
    }

    public CommandRegistry(MindContext context) {
        this(context, context.findService(JsonRpcDispatcher.class).orElseGet(() -> new JsonRpcDispatcher(context)));
    }

    public CommandRegistry(MindContext context, JsonRpcDispatcher dispatcher) {
        this.context = Objects.requireNonNull(context, "context");
        this.dispatcher = Objects.requireNonNull(dispatcher, "dispatcher");
        this.context.registerService(CommandRegistry.class, this);
        registerAllSafe();
    }

    /**
     * Registers a descriptor for a method in the discovery catalog (does not register a stub handler).
     */
    public void describeMethod(String name, String description, String schemaHint) {
        if (name == null || name.isBlank()) {
            return;
        }
        String cleanName = name.trim();
        catalog.put(cleanName, new MethodDescriptor(
                cleanName,
                extractNamespace(cleanName),
                description != null ? description : "",
                schemaHint != null ? schemaHint : "{}"
        ));
    }

    public Optional<MethodDescriptor> getDescriptor(String name) {
        return name == null ? Optional.empty() : Optional.ofNullable(catalog.get(name));
    }

    public List<MethodDescriptor> listDescriptors() {
        return List.copyOf(catalog.values());
    }

    public List<MethodDescriptor> listByNamespace(String namespace) {
        if (namespace == null || namespace.isBlank()) {
            return listDescriptors();
        }
        String target = namespace.trim();
        List<MethodDescriptor> out = new ArrayList<>();
        for (MethodDescriptor d : catalog.values()) {
            if (target.equals(d.namespace())) {
                out.add(d);
            }
        }
        return out;
    }

    public void setSessionInfoSupplier(Supplier<JsonObject> supplier) {
        sessionInfoSupplier.set(supplier);
    }

    public void setEventsFallbackSupplier(Function<JsonObject, JsonObject> supplier) {
        eventsFallbackSupplier.set(supplier);
    }

    /**
     * Registers an RPC handler only if no handler is currently bound to {@code method}.
     *
     * @return {@code true} if installed, {@code false} if an existing handler was preserved.
     */
    public boolean registerIfAbsent(String method, RpcHandler handler) {
        if (method == null || method.isBlank() || handler == null) {
            return false;
        }
        synchronized (registerLock) {
            if (context.getRpc(method).isPresent()) {
                return false;
            }
            context.registerRpc(method, handler);
            return true;
        }
    }

    /**
     * Safely populates the full 60+ RPC contract catalog and registers core meta RPCs
     * ({@code ping}, {@code rpc.methods}, {@code rpc.stats}, {@code rpc.catalog},
     * {@code session.info}, {@code events.recent}) without overwriting any existing handler.
     */
    public CommandRegistry registerAllSafe() {
        describeAllNamespaces();
        registerCoreMetaRpcs();
        return this;
    }

    private void registerCoreMetaRpcs() {
        registerIfAbsent("ping", this::handlePing);
        registerIfAbsent("rpc.methods", dispatcher::methodsJson);
        registerIfAbsent("rpc.stats", params -> dispatcher.statsJson());
        registerIfAbsent("rpc.catalog", this::catalogJson);
        registerIfAbsent("session.info", this::handleSessionInfo);
        registerIfAbsent("events.recent", this::handleEventsRecentFallback);
    }

    private JsonObject handlePing(JsonObject params) {
        JsonObject o = JsonUtil.ok();
        o.addProperty("mod", MOD_ID);
        o.addProperty("version", MOD_VERSION);
        o.addProperty("mcVersion", MC_VERSION);
        o.addProperty("ts", System.currentTimeMillis());
        o.addProperty("uptimeMs", Math.max(0L, System.currentTimeMillis() - startedAtMs));
        o.addProperty("rpcCount", context.listRpcMethods().size());
        return o;
    }

    private JsonObject handleSessionInfo(JsonObject params) {
        Supplier<JsonObject> supplier = sessionInfoSupplier.get();
        if (supplier != null) {
            JsonObject custom = supplier.get();
            if (custom != null) {
                return custom;
            }
        }
        JsonObject o = JsonUtil.ok();
        o.addProperty("mod", MOD_ID);
        o.addProperty("version", MOD_VERSION);
        o.addProperty("mcVersion", MC_VERSION);
        o.addProperty("pid", ProcessHandle.current().pid());
        o.addProperty("javaVersion", System.getProperty("java.version", "unknown"));
        o.addProperty("startedAtMs", startedAtMs);
        o.addProperty("uptimeMs", Math.max(0L, System.currentTimeMillis() - startedAtMs));
        o.addProperty("httpPort", readPortProp("oalgomind.httpPort", 28765));
        o.addProperty("tcpPort", readPortProp("oalgomind.tcpPort", 28766));
        o.addProperty("rpcCount", context.listRpcMethods().size());
        o.addProperty("catalogCount", catalog.size());
        return o;
    }

    private JsonObject handleEventsRecentFallback(JsonObject params) {
        Function<JsonObject, JsonObject> supplier = eventsFallbackSupplier.get();
        if (supplier != null) {
            JsonObject result = supplier.apply(params != null ? params : new JsonObject());
            if (result != null) {
                return result;
            }
        }
        JsonObject o = JsonUtil.ok();
        o.add("events", new JsonArray());
        o.addProperty("count", 0);
        o.addProperty("lastSeq", 0L);
        o.addProperty("since", JsonUtil.getLong(params, "since", 0L));
        o.addProperty("note", "EventBusStream not attached");
        return o;
    }

    /**
     * Builds the full dynamic discovery catalog combining static schema descriptors with live
     * registration state from {@link MindContext}.
     */
    public JsonObject catalogJson() {
        return catalogJson(null);
    }

    /**
     * Builds the dynamic discovery catalog with optional filters ({@code namespace},
     * {@code registeredOnly}).
     */
    public JsonObject catalogJson(JsonObject params) {
        String namespaceFilter = JsonUtil.getString(params, "namespace", null);
        boolean registeredOnly = JsonUtil.getBool(params, "registeredOnly", false);

        Set<String> liveMethods = context.listRpcMethods();
        Map<String, int[]> nsCounts = new TreeMap<>();
        JsonArray methodsArr = new JsonArray();
        int registeredInCatalog = 0;

        for (MethodDescriptor d : catalog.values()) {
            boolean isRegistered = liveMethods.contains(d.name());
            if (isRegistered) {
                registeredInCatalog++;
            }
            int[] counts = nsCounts.computeIfAbsent(d.namespace(), k -> new int[2]);
            counts[0]++;
            if (isRegistered) {
                counts[1]++;
            }

            if (namespaceFilter != null && !namespaceFilter.isBlank() && !namespaceFilter.equals(d.namespace())) {
                continue;
            }
            if (registeredOnly && !isRegistered) {
                continue;
            }
            methodsArr.add(d.toJson(isRegistered));
        }

        Set<String> undocumented = new TreeSet<>();
        for (String live : liveMethods) {
            if (!catalog.containsKey(live)) {
                undocumented.add(live);
                String ns = extractNamespace(live);
                int[] counts = nsCounts.computeIfAbsent(ns, k -> new int[2]);
                counts[1]++;
            }
        }

        JsonObject nsSummary = new JsonObject();
        for (Map.Entry<String, int[]> e : nsCounts.entrySet()) {
            JsonObject c = new JsonObject();
            c.addProperty("described", e.getValue()[0]);
            c.addProperty("registered", e.getValue()[1]);
            nsSummary.add(e.getKey(), c);
        }

        JsonArray undocArr = new JsonArray();
        for (String name : undocumented) {
            undocArr.add(name);
        }

        JsonObject out = JsonUtil.ok();
        out.addProperty("count", catalog.size());
        out.addProperty("returned", methodsArr.size());
        out.addProperty("registeredCount", liveMethods.size());
        out.addProperty("catalogRegisteredCount", registeredInCatalog);
        out.add("namespaces", nsSummary);
        out.add("methods", methodsArr);
        out.add("undocumentedRegistered", undocArr);
        return out;
    }

    public JsonRpcDispatcher dispatcher() {
        return dispatcher;
    }

    public MindContext context() {
        return context;
    }

    private void describeAllNamespaces() {
        // core / meta / events / state / perf
        describeMethod("ping", "Health and version probe", "{}");
        describeMethod("rpc.methods", "List registered RPC method names (optional catalog details)", "{details?:bool, describe?:bool}");
        describeMethod("rpc.stats", "Return global RPC counts and per-method latency metrics", "{}");
        describeMethod("rpc.catalog", "Return full RPC descriptor catalog with live registration state", "{namespace?:string, registeredOnly?:bool}");
        describeMethod("session.info", "Return active session metadata (ports, pid, versions; never secrets)", "{}");
        describeMethod("events.recent", "Read recent events from the real-time event ring buffer", "{since?:long, topics?:string[], limit?:int}");
        describeMethod("events.stats", "Return event bus ring buffer counts and subscriber statistics", "{}");
        describeMethod("state.snapshot", "Unified compact snapshot of player, world, UI, perf, threats, and alerts", "{includeInventory?:bool}");
        describeMethod("perf.stats", "Return FPS, frame time, JVM heap, and integrated server TPS/MSPT", "{}");

        // vision.*
        describeMethod("vision.capture", "Capture current frame (base64 PNG/JPEG) with optional overlay metadata", "{format?:string, maxWidth?:int, maxHeight?:int, quality?:float, downscale?:int, overlay?:bool}");
        describeMethod("vision.save", "Capture current frame and save directly to disk", "{path:string, format?:string, maxWidth?:int, maxHeight?:int, quality?:float, downscale?:int}");
        describeMethod("vision.info", "Return render target dimensions, FOV, camera pose, and capture capabilities", "{}");
        describeMethod("vision.panorama", "Sweep camera across cardinal/octant angles and capture multi-view contact sheet", "{angles?:int, pitches?:double[], settleFrames?:int, downscale?:int}");

        // spatial.*
        describeMethod("spatial.scan", "Scan palette-compressed 3D voxel grid with semantic flags and light levels", "{rx?:int, ry?:int, rz?:int, cx?:int, cy?:int, cz?:int, compact?:bool}");
        describeMethod("spatial.find_blocks", "Search nearby blocks by substring, tag, or category sorted by distance", "{query?:string, category?:string, rx?:int, ry?:int, rz?:int, limit?:int}");
        describeMethod("spatial.heightmap", "Compute 2D top-down walkable elevation and hazard map around player", "{radius?:int, cx?:int, cz?:int}");
        describeMethod("spatial.block_at", "Inspect exact BlockState ID, properties, and light levels at coordinates", "{x:int, y:int, z:int}");

        // hazard.*
        describeMethod("hazard.scan", "Scan surrounding area for lava, fire, falling blocks, drops, suffocation, and explosives", "{radius?:int}");
        describeMethod("hazard.check_block", "Evaluate safety risk of breaking or standing near a specific block", "{x:int, y:int, z:int}");

        // entity.*
        describeMethod("entity.scan", "Scan nearby entities, vehicles, projectiles, items, and players with bearing/elevation", "{radius?:double, filter?:string, limit?:int}");
        describeMethod("entity.nearest", "Find nearest entity matching optional type or category filter", "{type?:string, category?:string, radius?:double}");
        describeMethod("entity.threats", "List hostile entities and incoming projectiles sorted by urgency/ETA", "{radius?:double}");
        describeMethod("entity.interact", "Right-click interact with or attack a target entity", "{uuid?:string, entityId?:int, action?:string, hand?:string}");

        // player.*
        describeMethod("player.vitals", "Return position, velocity, orientation, health, hunger, air, XP, and mob effects", "{}");
        describeMethod("player.inventory", "Return hotbar, main inventory, armor, offhand, and optional modded slots", "{includeTooltips?:bool}");

        // audio.*
        describeMethod("audio.recent", "Read recent spatialized audio events with bearing, elevation, and category", "{since?:long, limit?:int, category?:string, minVolume?:float}");
        describeMethod("audio.stats", "Return audio sense ring buffer and category statistics", "{}");
        describeMethod("audio.clear", "Clear captured audio ring buffer", "{}");

        // chat.* + toasts/hud
        describeMethod("chat.recent", "Read recent incoming and outgoing chat/system messages", "{since?:long, limit?:int}");
        describeMethod("chat.send", "Send a chat message or slash command from the client player", "{message:string}");
        describeMethod("chat.clear", "Clear captured chat ring buffer", "{}");
        describeMethod("toasts.recent", "Read recent advancement, recipe, and system toasts", "{since?:long, limit?:int}");
        describeMethod("hud.messages", "Return current title, subtitle, and actionbar HUD text", "{}");

        // logs.*
        describeMethod("logs.recent", "Read recent Log4j2 log lines with optional level/logger/substring filters", "{since?:long, limit?:int, level?:string, search?:string, logger?:string}");
        describeMethod("logs.stats", "Return captured log counts grouped by severity", "{}");
        describeMethod("logs.clear", "Clear captured log ring buffer", "{}");

        // ui.*
        describeMethod("ui.inspect", "Deeply inspect active Screen widgets, container slots, and mod machine gauges", "{includeTooltips?:bool, includeHidden?:bool}");
        describeMethod("ui.widgets", "Enumerate interactive widgets on the active Screen", "{includeHidden?:bool}");
        describeMethod("ui.slots", "Enumerate container menu slots and held/carried item stack", "{includeTooltips?:bool}");
        describeMethod("ui.summary", "Compact token-efficient text outline of the active GUI", "{}");
        describeMethod("ui.mod_state", "Extract soft-reflection machine energy/fluid/pressure/JEI/quest data for active UI", "{}");
        describeMethod("ui.click", "Click active Screen by coordinates, widget index, text substring, or class name", "{x?:double, y?:double, widgetIndex?:int, text?:string, classContains?:string, button?:int, doubleClick?:bool}");
        describeMethod("ui.drag", "Drag mouse on active Screen between two coordinates", "{x1:double, y1:double, x2:double, y2:double, button?:int, steps?:int}");
        describeMethod("ui.scroll", "Scroll mouse wheel on active Screen", "{x?:double, y?:double, deltaX?:double, deltaY:double}");
        describeMethod("ui.hover", "Move cursor over coordinates or widget on active Screen", "{x?:double, y?:double, widgetIndex?:int, text?:string}");
        describeMethod("ui.type", "Type text into focused or targeted EditBox with optional clear and Enter", "{text:string, widgetIndex?:int, targetText?:string, clear?:bool, submit?:bool}");
        describeMethod("ui.key", "Send keyboard press, release, or tap event with modifiers", "{key:string, action?:string, shift?:bool, ctrl?:bool, alt?:bool}");
        describeMethod("ui.slot", "Perform ContainerInput action on a container slot", "{slotIndex:int, action?:string, button?:int, waitTicks?:int}");
        describeMethod("ui.close", "Close active container or Screen", "{}");
        describeMethod("ui.open_inventory", "Open player inventory screen", "{}");
        describeMethod("ui.list_keys", "List all registered KeyMappings, bound keys, and categories", "{category?:string, search?:string}");
        describeMethod("ui.press_keybind", "Tap or hold a KeyMapping by name", "{name:string, holdTicks?:int}");
        describeMethod("ui.jei_search", "Set JEI overlay search filter text", "{query:string}");

        // input.*
        describeMethod("input.set", "Set virtual movement/key override flags for a duration in ticks", "{forward?:bool, back?:bool, left?:bool, right?:bool, jump?:bool, sneak?:bool, sprint?:bool, durationTicks?:int}");
        describeMethod("input.move", "Convenience directional movement override for N ticks", "{forward?:bool, back?:bool, left?:bool, right?:bool, jump?:bool, sneak?:bool, sprint?:bool, ticks?:int}");
        describeMethod("input.stop", "Clear all active virtual movement and button overrides", "{}");
        describeMethod("input.hotbar", "Select hotbar slot 0-8", "{slot:int}");
        describeMethod("input.action", "Trigger player action (attack, use, jump, drop, swap_offhand)", "{action:string, holdTicks?:int}");

        // aim.*
        describeMethod("aim.look", "Smoothly rotate or snap camera to yaw/pitch", "{yaw:float, pitch:float, speedDegPerTick?:double, instant?:bool}");
        describeMethod("aim.look_at", "Aim camera toward world coordinates", "{x:double, y:double, z:double, speedDegPerTick?:double, instant?:bool}");
        describeMethod("aim.look_entity", "Aim camera at entity with optional velocity lead prediction", "{uuid?:string, entityId?:int, lead?:bool, part?:string, speedDegPerTick?:double}");
        describeMethod("aim.stop", "Cancel ongoing smooth aim interpolation", "{}");

        // nav.*
        describeMethod("nav.plan", "Compute bounded 3D A* path without moving", "{x:double, y:double, z:double, tolerance?:double, allowDig?:bool, allowPlace?:bool, allowFly?:bool, avoidHazards?:bool, maxNodes?:int}");
        describeMethod("nav.goto", "Start autonomous navigation task to target coordinates", "{x:double, y:double, z:double, tolerance?:double, allowDig?:bool, allowPlace?:bool, allowFly?:bool, avoidHazards?:bool}");
        describeMethod("nav.follow_entity", "Continuously navigate to follow a target entity", "{uuid?:string, entityId?:int, distance?:double}");
        describeMethod("nav.stop", "Cancel active navigation task and release virtual inputs", "{}");

        // mine.*
        describeMethod("mine.block", "Safely mine a single block with hazard gating and best-tool selection", "{x:int, y:int, z:int, force?:bool}");
        describeMethod("mine.vein", "Flood-fill and safely mine connected matching ore/block vein", "{x:int, y:int, z:int, maxBlocks?:int, force?:bool}");
        describeMethod("mine.tunnel", "Safely excavate a 1x2 or 3x3 tunnel in a direction with optional torches", "{length:int, width?:int, height?:int, direction?:string, torches?:bool, force?:bool}");
        describeMethod("mine.quarry", "Safely excavate a rectangular quarry region", "{x0:int, y0:int, z0:int, x1:int, y1:int, z1:int, force?:bool}");
        describeMethod("mine.check_safety", "Run pre-break hazard safety check on target block without breaking", "{x:int, y:int, z:int}");
        describeMethod("mine.stop", "Cancel active mining task and stop digging", "{}");

        // survival.*
        describeMethod("survival.status", "Return survival reflex daemon state and active emergency triggers", "{}");
        describeMethod("survival.configure", "Enable/disable individual survival reflexes and tune thresholds", "{autoEat?:bool, eatThreshold?:int, autoArmor?:bool, autoOffhand?:bool, lavaRescue?:bool, mlgFall?:bool, drowningRescue?:bool, creeperReflex?:bool, autoTorch?:bool}");
        describeMethod("survival.eat_now", "Immediately eat best available food from hotbar/inventory", "{}");
        describeMethod("survival.equip_best", "Equip highest-protection armor and defensive offhand item", "{}");

        // combat.*
        describeMethod("combat.engage", "Engage target entity or nearest hostile using melee, bow, or modded firearm", "{uuid?:string, entityId?:int, weaponMode?:string, maxTicks?:int}");
        describeMethod("combat.shoot", "Aim and fire vanilla ranged weapon or modded firearm (TaCZ/PointBlank/JEG/NTGL)", "{uuid?:string, entityId?:int, x?:double, y?:double, z?:double, rounds?:int, ads?:bool}");
        describeMethod("combat.reload", "Trigger reload keybind for held modded firearm and monitor completion", "{wait?:bool}");
        describeMethod("combat.weapon_info", "Inspect held weapon classification, DPS hints, ammo, fire mode, and reload state", "{}");
        describeMethod("combat.stop", "Stop active combat task and release attack/ADS inputs", "{}");

        // craft.*
        describeMethod("craft.plan", "Compute cycle-safe recursive crafting dependency tree and missing materials", "{item:string, count?:int}");
        describeMethod("craft.execute", "Execute 2x2 inventory or 3x3 crafting table recipe autonomously", "{item:string, count?:int, tablePos?:int[]}");
        describeMethod("craft.smelt", "Automate furnace/smoker/blast_furnace input, fuel, wait, and output collection", "{item:string, count?:int, fuel?:string, x?:int, y?:int, z?:int}");
        describeMethod("craft.machine_run", "Load inputs into container slots, wait for output increase, and collect", "{x:int, y:int, z:int, inputSlots?:int[], outputSlots?:int[], timeoutTicks?:int}");

        // block.*
        describeMethod("block.place", "Select and reach-checked place a block against a support face", "{x:int, y:int, z:int, item:string, face?:string, sneak?:bool}");
        describeMethod("block.interact", "Right-click a block/machine with optional multi-click assembly and UI wait", "{x:int, y:int, z:int, face?:string, hand?:string, assembleClicks?:int, waitScreenTicks?:int}");
        describeMethod("block.break", "Break block at coordinates in creative or survival mode", "{x:int, y:int, z:int, face?:string}");
        describeMethod("block.use_item", "Use currently held item (bucket, wrench, food, spawn egg)", "{item?:string, hand?:string, holdTicks?:int}");

        // schematic.*
        describeMethod("schematic.list", "List available schematic blueprints (.nbt, .schem, .litematic, .json)", "{dirs?:string[]}");
        describeMethod("schematic.inspect", "Parse and inspect schematic size, palette, block count, and metadata", "{path:string}");
        describeMethod("schematic.bom", "Compute sorted bill of materials for a schematic blueprint", "{path:string}");
        describeMethod("schematic.build", "Build schematic in player survival mode or accelerated test mode", "{path?:string, name?:string, originX:int, originY:int, originZ:int, mode?:string, postPlaceCmds?:string[]}");
        describeMethod("schematic.verify_placed", "Verify placed world blocks against schematic origin block-by-block", "{path?:string, name?:string, originX:int, originY:int, originZ:int}");
        describeMethod("schematic.clear_region", "Clear region occupied by schematic", "{path?:string, name?:string, originX:int, originY:int, originZ:int}");

        // factory.*
        describeMethod("factory.snapshot", "Capture BlockEntity NBT and Transfer API capabilities (item/fluid/energy) at coordinates", "{x:int, y:int, z:int}");
        describeMethod("factory.verify", "Run strict before/after delta proof checks and optional GUI verification", "{specs:object[], waitTicks?:int, guiTargets?:object[]}");
        describeMethod("factory.load_manifest", "Load manifest_part1.json and manifest_part2.json definitions for all 49 factories", "{dir?:string}");

        // knowledge.*
        describeMethod("knowledge.mods", "List loaded mods with modId, displayName, version, and description", "{query?:string, limit?:int}");
        describeMethod("knowledge.search", "Search indexed modpack mods, blocks, items, fluids, entities, menus, and tags", "{q:string, type?:string, modId?:string, limit?:int}");
        describeMethod("knowledge.describe", "Return detailed indexed metadata for a registry ID and kind", "{id:string, kind?:string}");
        describeMethod("knowledge.tags", "List or query registry tags", "{query?:string, kind?:string, limit?:int}");
        describeMethod("knowledge.stats", "Return knowledge index counts and build status", "{}");
        describeMethod("knowledge.reindex", "Rebuild live runtime registry knowledge index", "{}");
        describeMethod("knowledge.recipes", "List recipes producing a given item ID", "{item:string, type?:string, limit?:int}");
        describeMethod("knowledge.uses", "List recipes consuming a given item ID as ingredient", "{item:string, limit?:int}");
        describeMethod("knowledge.recipe_tree", "Resolve cycle-safe recursive crafting dependency tree", "{item:string, depth?:int}");
        describeMethod("knowledge.recipe_types", "List indexed recipe types with counts and sample outputs", "{}");
        describeMethod("knowledge.ages", "Read OalgoCraft Ages progression unlocks and gated content", "{}");
        describeMethod("knowledge.quests", "Search FTB Quests chapters, tasks, and rewards", "{query?:string, chapter?:string, limit?:int}");
        describeMethod("knowledge.guides", "Search Patchouli, GuideME, Modonomicon, and modpack markdown guides", "{query?:string, modId?:string, limit?:int}");
        describeMethod("knowledge.kubejs", "Search KubeJS script filenames and custom/removed recipes", "{query?:string, limit?:int}");
        describeMethod("knowledge.pack_summary", "Return summarized modpack Ages, quests, guides, and KubeJS counts", "{}");
        describeMethod("knowledge.playbook", "Fetch structured Minecraft/OalgoCraft operational playbook entry or search", "{topic?:string, query?:string}");
        describeMethod("knowledge.topics", "List available playbook topics across vanilla and major mods", "{}");

        // world.*
        describeMethod("world.status", "Return session state (title/connecting/in_world), world, pos, time, weather", "{}");
        describeMethod("world.list_saves", "List singleplayer save folders with level.dat presence and timestamp", "{}");
        describeMethod("world.open", "Open a singleplayer save world cleanly (disconnecting first if needed)", "{name:string}");
        describeMethod("world.create_flat", "Create and load a fresh superflat creative QA world", "{name?:string, seed?:long}");
        describeMethod("world.join_server", "Connect to a multiplayer server host:port", "{address:string}");
        describeMethod("world.disconnect", "Disconnect cleanly to TitleScreen", "{}");
        describeMethod("world.command", "Execute a slash command via client player connection", "{command:string, waitTicks?:int}");
        describeMethod("world.set_state", "Configure gamemode, time, weather, difficulty, gamerule, or teleport", "{gameMode?:string, time?:string, weather?:string, difficulty?:string, tp?:double[], gamerules?:object}");
        describeMethod("world.reset_arena", "Clear and regenerate a flat testing arena via chunked /fill", "{x0:int, y0:int, z0:int, x1:int, y1:int, z1:int, floorBlock?:string}");
        describeMethod("world.respawn", "Respawn player if dead", "{}");
        describeMethod("world.dismiss_pause", "Dismiss pause or modal screen so automation continues", "{}");

        // task.*
        describeMethod("task.list", "List active tasks and optionally completed task history", "{includeDone?:bool}");
        describeMethod("task.status", "Inspect status, progress, and result of a specific task ID", "{id:string}");
        describeMethod("task.cancel", "Cancel a running task by ID", "{id:string}");
        describeMethod("task.cancel_all", "Cancel all currently running tasks", "{}");
        describeMethod("task.clear_history", "Clear finished task history buffer", "{}");

        // macro.*
        describeMethod("macro.run", "Start a declarative JSON macro action sequence as a cancellable task", "{name?:string, steps:object[], vars?:object}");
        describeMethod("macro.status", "Inspect progress and step-by-step results of a running macro", "{id:string}");
        describeMethod("macro.cancel", "Cancel a running macro script by ID", "{id:string}");

        // errors.*
        describeMethod("errors.recent", "Read recent CrashShield-caught UI/BER/mod exceptions", "{since?:long, limit?:int}");
        describeMethod("errors.stats", "Return deduplicated CrashShield exception counts and mod hints", "{}");
        describeMethod("errors.clear", "Clear CrashShield exception ring buffer", "{}");

        // raycast.*
        describeMethod("raycast.probe", "Cast multi-distance ray against blocks and entities from eye or explicit angles", "{yaw?:float, pitch?:float, distance?:double}");
        describeMethod("raycast.block_entity", "Dump authoritative BlockEntity NBT metadata at coordinates", "{x:int, y:int, z:int}");
        describeMethod("raycast.capabilities", "Query NeoForge Transfer API item/fluid/energy capabilities on all 6 faces", "{x:int, y:int, z:int}");

        // companion.* (embodied AI companions + optional Simple Voice Chat + optional FBXCraft 3D avatars)
        describeMethod("companion.spawn", "Summon an AI companion from preset or custom profile", "{preset?:string, name?:string, role?:string, skinId?:string, aiMode?:string, slim?:bool, autoChat?:bool, voiceEnabled?:bool, fbxModel?:string, fbxPose?:string, heightOffset?:float, poseLock?:bool, autoStand?:bool, x?:double, y?:double, z?:double}");
        describeMethod("companion.dismiss", "Dismiss a companion by name/UUID or all owned companions", "{name?:string, uuid?:string, all?:bool}");
        describeMethod("companion.recover", "Reclaim an unloaded companion from its saved chunk or restore it from CompanionSavedData near an online owner", "{name?:string, companion_id?:string, uuid?:string, player?:string, owner?:string}");
        describeMethod("companion.list", "List active AI companions visible to the requester", "{all?:bool}");
        describeMethod("companion.status", "Return full vitals, pose, task queue, inventory summary, and voice state for a companion", "{name?:string, uuid?:string}");
        describeMethod("companion.say", "Send an in-game chat message spoken by a companion (cancels pending hybrid fallback)", "{name?:string, uuid?:string, text:string}");
        describeMethod("companion.order", "Submit a natural-language Italian/English command to a companion", "{name?:string, uuid?:string, text:string}");
        describeMethod("companion.mode", "Change companion AI mode (external, hybrid, local)", "{name?:string, uuid?:string, mode:string}");
        describeMethod("companion.teleport", "Teleport a companion to a named player (cross-dimension safe via toPlayer), requester, or explicit coordinates", "{name?:string, uuid?:string, toPlayer?:string|bool, dimension?:string, x?:double, y?:double, z?:double}");
        describeMethod("companion.follow", "Instruct companion to follow requester or named target player", "{name?:string, uuid?:string, target?:string, minDist?:double, maxDist?:double}");
        describeMethod("companion.stay", "Instruct companion to hold current position", "{name?:string, uuid?:string}");
        describeMethod("companion.goto", "Navigate companion to target world coordinates", "{name?:string, uuid?:string, x:double, y:double, z:double}");
        describeMethod("companion.mine", "Mine matching blocks safely around companion using best tool", "{name?:string, uuid?:string, query:string, count?:int, radius?:int}");
        describeMethod("companion.chop", "Chop nearby trees with optional sapling replanting", "{name?:string, uuid?:string, count?:int, radius?:int, replant?:bool}");
        describeMethod("companion.break", "Break a specific block via companion FakePlayer bridge", "{name?:string, uuid?:string, x:int, y:int, z:int}");
        describeMethod("companion.place", "Place a block from companion inventory at coordinates", "{name?:string, uuid?:string, x:int, y:int, z:int, item:string, face?:string}");
        describeMethod("companion.interact", "Right-click a block or entity via companion FakePlayer bridge", "{name?:string, uuid?:string, x?:int, y?:int, z?:int, face?:string, entityUuid?:string}");
        describeMethod("companion.craft", "Craft an item/recipe from companion inventory via server RecipeManager with optional auto-sourcing from nearby storage", "{name?:string, uuid?:string, item:string, count?:int, pullFromStorage?:bool, storageRadius?:int, allowTerminalAutocraft?:bool}");
        describeMethod("companion.smelt", "Smelt/cook/blast/smoke items using nearby furnaces, smokers, or blast furnaces with automatic storage sourcing and fuel loading", "{name?:string, uuid?:string, item:string, count?:int, storageRadius?:int}");
        describeMethod("companion.craft_tree", "Resolve cycle-safe recursive crafting dependency tree with live companion inventory and nearby storage availability", "{item:string, count?:int, maxDepth?:int, storageRadius?:int, name?:string, uuid?:string}");
        describeMethod("companion.store", "Store matching items from companion inventory into a container", "{name?:string, uuid?:string, x:int, y:int, z:int, filter?:string}");
        describeMethod("companion.take", "Take matching items from a container into companion inventory", "{name?:string, uuid?:string, x:int, y:int, z:int, query?:string, count?:int}");
        describeMethod("companion.scan_storage", "Scan nearby chests, double chests, barrels, Storage Drawers, Sophisticated Storage, AE2 ME, RS2, and SSN terminals", "{name?:string, uuid?:string, radius?:int, query?:string, maxContainers?:int, maxItems?:int}");
        describeMethod("companion.search_storage", "Search nearby vanilla, modded, and digital storage networks by item ID, display name, or tag", "{name?:string, uuid?:string, query:string, radius?:int, limit?:int}");
        describeMethod("companion.withdraw", "Withdraw matching items from nearby chests, drawers, or AE2/RS2/SSN digital terminals into companion inventory", "{name?:string, uuid?:string, query:string, count?:int, radius?:int, x?:int, y?:int, z?:int}");
        describeMethod("companion.deposit", "Deposit matching items from companion inventory into nearby chests, drawers, or AE2/RS2/SSN digital terminals", "{name?:string, uuid?:string, filter?:string, radius?:int, x?:int, y?:int, z?:int}");
        describeMethod("companion.terminal_autocraft", "Submit an autocrafting job to a nearby AE2 ME or Refined Storage 2 digital terminal", "{name?:string, uuid?:string, item:string, count?:int, radius?:int, x?:int, y?:int, z?:int}");
        describeMethod("companion.give", "Transfer items from companion inventory to owner", "{name?:string, uuid?:string, query:string, count?:int}");
        describeMethod("companion.drop", "Drop items from companion inventory onto the ground with temporary pickup suppression", "{name?:string, uuid?:string, query?:string, count?:int}");
        describeMethod("companion.equip", "Equip specified item or auto-equip best armor/weapon", "{name?:string, uuid?:string, query?:string, auto?:bool}");
        describeMethod("companion.attack", "Engage a specific entity UUID or hostile target using smart ranged (bow/crossbow/TaCZ) + melee combos & shield blocking", "{name?:string, uuid?:string, targetUuid?:string, entityType?:string, type?:string}");
        describeMethod("companion.shoot", "Aim with gravity/velocity ballistic lead, enforce friendly-fire & LOS safety, and fire bow, crossbow, trident, throwable, or TaCZ firearm at a target", "{name?:string, uuid?:string, targetUuid?:string, entityType?:string, weapon?:string}");
        describeMethod("companion.combat_style", "Set companion autonomous combat style (auto, melee, ranged, defensive, passive)", "{name?:string, uuid?:string, style:string}");
        describeMethod("companion.guard", "Guard requester or named target player against nearby hostiles using ranged weapons, melee combos, and shield blocking", "{name?:string, uuid?:string, target?:string, radius?:double}");
        describeMethod("companion.build_schematic", "Build a schematic blueprint bottom-up outside-in with full block orientation, optional palette overrides, rotation/mirror, and auto-supply", "{name?:string, uuid?:string, schematic:string, x?:int, y?:int, z?:int, originX?:int, originY?:int, originZ?:int, dryRun?:bool, palette?:object, autoSupplyFromInventory?:bool, rotation?:string, mirror?:string}");
        describeMethod("companion.create_schematic", "Capture an in-world 3D block region (clamped up to 32x32x32, preserving BlockState properties & BOM) into a reusable JSON schematic", "{name?:string, uuid?:string, schematicName:string, x1:int, y1:int, z1:int, x2:int, y2:int, z2:int}");
        describeMethod("companion.list_schematics", "List available schematic blueprints (.json, .nbt, .schem, .litematic) with dimensions and BOM summaries", "{}");
        describeMethod("companion.play_animation", "Play any of 192 FBXCraft v4 smooth 3D animations (exact ID or bilingual IT/EN alias) with speed, cross-fade blend, loop, layer mask, and duration, or 'auto'/'stop' to fade back", "{name?:string, uuid?:string, animation:string, speed?:float, blendSec?:float, loop?:bool, layer?:string, durationSec?:float}");
        describeMethod("companion.list_animations", "List available FBXCraft v4 3D animations filtered by optional category and bilingual IT/EN query", "{category?:string, query?:string}");
        describeMethod("companion.hug", "Approach a target player (or owner) to 0.72 blocks, align smoothly face-to-face, trigger warm expression, and perform a realistic hug animation", "{name?:string, uuid?:string, target?:string, style?:string, durationSec?:float}");
        describeMethod("companion.caress", "Approach a target player (or owner) to 0.95 blocks, align smoothly, trigger warm expression, and perform a tender caress/headpat animation", "{name?:string, uuid?:string, target?:string, style?:string, durationSec?:float}");
        describeMethod("companion.dance", "Perform a matching or non-repeating random dance from all 60 choreography clips across 6 dance families with smooth blending", "{name?:string, uuid?:string, style?:string, durationSec?:float}");
        describeMethod("companion.inventory", "Inspect companion main, hotbar, armor, and offhand inventory", "{name?:string, uuid?:string}");
        describeMethod("companion.stop", "Cancel companion current task queue and active speech", "{name?:string, uuid?:string, all?:bool}");
        describeMethod("companion.pov", "Capture companion first-person POV JPEG (cached bus -> live client Textured/GPU S2C/C2S -> Engine C server synthesizer) enriched with semantic scene", "{name?:string, uuid?:string, width?:int, height?:int, quality?:float, format?:string, includeBase64?:bool, includeScene?:bool, allowCached?:bool, maxAgeMs?:long, timeoutMs?:long, yaw?:float, pitch?:float, range?:int}");
        describeMethod("companion.pov_stream", "Start, stop, inspect, or fetch latest frame from continuous shader-safe client-to-server companion POV JPEG stream", "{name?:string, uuid?:string, action?:string, enabled?:bool, fps?:float, width?:int, height?:int, quality?:float, maxAgeMs?:long, includeBase64?:bool, includeScene?:bool, player?:string}");
        describeMethod("companion.task_status", "Return detailed live companion task state (current done/target progress, queued tasks, lastCompleted, lastFailed, history)", "{name?:string, uuid?:string, historyLimit?:int}");
        describeMethod("companion.scan_area", "Fast single-RPC 3D scan around companion returning grouped blocks, trees, ores, chests, crafting tables, workstations, hazards, dry flat build pads (5x5/7x7), entities, and players", "{name?:string, uuid?:string, radius?:int, yRange?:int, padSizes?:int[], maxTargetsPerCategory?:int}");
        describeMethod("companion.look_around", "Sample real block map RGB colors, biome, weather, sky visibility, and visible entities around companion", "{name?:string, uuid?:string, range?:int, direction?:string}");
        describeMethod("companion.look_at", "Aim companion head, body, and POV camera at owner gaze, entity/player, coordinates, yaw/pitch, or cardinal direction", "{name?:string, uuid?:string, mode?:string, target?:string, x?:double, y?:double, z?:double, yaw?:float, pitch?:float, direction?:string}");
        describeMethod("companion.lookup_recipe", "Query live server RecipeManager (crafting, smelting, blasting, smoking, stonecutting, smithing, modded) by output or input item ID/substring", "{query:string, mode?:string, type?:string, limit?:int, name?:string, uuid?:string}");
        describeMethod("companion.set_avatar", "Assign an optional FBXCraft 3D avatar model key to a companion (or 'none' for 64x64 PNG)", "{name?:string, uuid?:string, model:string}");
        describeMethod("companion.list_avatars", "List available FBXCraft 3D avatar models, poses, and configured default model", "{}");
        describeMethod("companion.set_outfit", "Toggle or set a numeric FBXCraft outfit/menu/expression value on a companion with fuzzy matching (or reset all overrides)", "{name?:string, uuid?:string, path?:string, value?:float, enabled?:bool, reset?:bool}");
        describeMethod("companion.list_outfits", "List available FBXCraft outfit sets, toggles, sliders, expressions, and active overrides for a companion or model", "{name?:string, uuid?:string, model?:string}");
        describeMethod("companion.set_pose", "Set an optional FBXCraft GoGoLoco pose on a companion with fuzzy matching (preserving height/lock options)", "{name?:string, uuid?:string, pose:string}");
        describeMethod("companion.get_avatar_catalog", "Return full structured FBXCraft avatar catalog (Outfit Sets, Toggles, Sliders, Expressions, Material Swaps, Groups, current values, GoGoLoco state)", "{name?:string, uuid?:string, model?:string, includeRaw?:bool}");
        describeMethod("companion.apply_outfit_set", "Atomically apply a named FBXCraft Outfit Set (preset) on a companion with case-insensitive/partial name matching", "{name?:string, uuid?:string, preset:string}");
        describeMethod("companion.set_outfit_batch", "Atomically apply a map of FBXCraft menu paths to values ({togglePath: value}) in one call", "{name?:string, uuid?:string, values:object, resetFirst?:bool}");
        describeMethod("companion.reset_outfit", "Reset all FBXCraft outfit toggles, sliders, and expressions on a companion to model defaults", "{name?:string, uuid?:string}");
        describeMethod("companion.set_gogoloco", "Set GoGoLoco pose, height_offset (-1.0..1.5), pose_lock, and auto_stand options on a companion", "{name?:string, uuid?:string, pose?:string, height_offset?:float, pose_lock?:bool, auto_stand?:bool, reset?:bool}");
        describeMethod("companion.list_gogoloco", "List all GoGoLoco poses by category, option ranges, and companion's current GoGoLoco state", "{name?:string, uuid?:string, category?:string}");
        describeMethod("companion.compound_appearance", "Atomically apply an Outfit Set, toggle/slider overrides, named facial expression, and GoGoLoco pose/options in a single call", "{name?:string, uuid?:string, outfit_set?:string, toggles?:object, reset_first?:bool, expression?:string, duration_sec?:float, pose?:string, height_offset?:float, pose_lock?:bool, auto_stand?:bool}");
        describeMethod("companion.set_expression", "Set a named FBXCraft facial expression with optional duration in seconds, or 'clear'/'none' to return to neutral", "{name?:string, uuid?:string, expression:string, duration_sec?:float}");
        describeMethod("companion.set_auto_emote", "Configure autonomous emotion-to-expression reactions and contextual idle GoGoLoco posing on a companion", "{name?:string, uuid?:string, auto_emotes?:bool, auto_idle_pose?:bool, idle_delay_sec?:int}");
        describeMethod("companion.save_favorite_outfit", "Save companion's current Outfit Set, menu toggles, and GoGoLoco state into a named favorite slot", "{name?:string, uuid?:string, slot:string}");
        describeMethod("companion.apply_favorite_outfit", "Atomically restore a saved favorite outfit slot (Outfit Set, toggles, and optional GoGoLoco state) on a companion", "{name?:string, uuid?:string, slot:string, include_pose?:bool}");
        describeMethod("companion.speak_audio", "Stream WAV/PCM16 audio (base64, <=2 MiB) for companion playback over Simple Voice Chat", "{name?:string, uuid?:string, audioBase64:string, format?:string, label?:string, interrupt?:bool}");
        describeMethod("companion.voice_status", "Return Simple Voice Chat availability, hearing config, and speaking status", "{}");
        describeMethod("companion.voice_recent", "List recent in-memory heard player voice utterance metadata", "{limit?:int}");
        describeMethod("companion.voice_audio", "Fetch base64 WAV16k audio for a recent utterance ID (in-memory only)", "{utteranceId:string}");
        describeMethod("companion.voice_stop", "Stop active companion voice playback (one or all)", "{name?:string, uuid?:string, all?:bool}");
        describeMethod("companion.voice_config", "Update companion voice hearing, mute, radius, distance, or group chat settings", "{hearingEnabled?:bool, hearingRadius?:double, voiceDistance?:double, allowGroupChat?:bool, muted?:bool}");
        describeMethod("companion.voice_profile", "Get or update per-companion voice identity (voiceId, lang, speed, pitch, volume, style, bargeInEnabled) and emotion prosody hints", "{name?:string, uuid?:string, voiceId?:string, voiceLang?:string, voiceSpeed?:number, voicePitch?:number, voiceVolume?:number, voiceStyle?:string, bargeInEnabled?:bool, emotion?:string}");
        describeMethod("companion.voice_test", "Play a clean mastered two-syllable speech-envelope test clip on a companion to verify audio playback and real-time FBX lip-sync", "{name?:string, uuid?:string, emotion?:string, interrupt?:bool}");

        // debug.* (live co-op mod diagnostics & server perf)
        describeMethod("debug.inspect_block", "Inspect BlockState, BlockEntity NBT, capabilities, light, and redstone at coordinates", "{x:int, y:int, z:int, dimension?:string}");
        describeMethod("debug.inspect_entity", "Inspect entity attributes, equipment, effects, NBT summary, and riders", "{uuid?:string, name?:string}");
        describeMethod("debug.inspect_area", "Audit area entities, mob-spam hotspots, ticking BlockEntities, chunks, and hazards", "{x?:int, y?:int, z?:int, radius?:int, dimension?:string}");
        describeMethod("debug.test_block", "Run OP/SP automated block placement, interaction, and error-capture smoke test", "{companion?:string, blockId:string, x?:int, y?:int, z?:int, interact?:bool, cleanup?:bool}");
        describeMethod("debug.test_item", "Run OP/SP automated item equip, DataComponent inspection, and safe-use test", "{companion?:string, itemId:string, action?:string}");
        describeMethod("debug.test_recipe", "Verify recipe presence, ingredients, and craftability on server", "{output:string}");
        describeMethod("debug.test_entity", "Run OP/SP temporary entity spawn, tick inspection, and cleanup smoke test", "{companion?:string, entityTypeId:string, cleanup?:bool}");
        describeMethod("debug.audit_mod", "Summarize registered content and flag area issues for a mod namespace", "{modId:string, radius?:int}");
        describeMethod("debug.server_perf", "Return server TPS, mean/p95/max MSPT, JVM heap, threads, and dimension counts", "{}");
        describeMethod("debug.server_logs", "Read recent server WARN/ERROR log entries captured by OalgoServerLogAppender", "{since?:long, limit?:int, level?:string}");
    }

    private static String extractNamespace(String methodName) {
        int dot = methodName.indexOf('.');
        return dot > 0 ? methodName.substring(0, dot) : "core";
    }

    private static int readPortProp(String key, int fallback) {
        try {
            String raw = System.getProperty(key);
            if (raw == null || raw.isBlank()) {
                return fallback;
            }
            int parsed = Integer.parseInt(raw.trim());
            return (parsed > 0 && parsed <= 65535) ? parsed : fallback;
        } catch (NumberFormatException ignored) {
            return fallback;
        }
    }

    /**
     * Immutable catalog entry describing an OalgoMind RPC method.
     */
    public record MethodDescriptor(String name, String namespace, String description, String schemaHint) {
        public JsonObject toJson(boolean registered) {
            JsonObject o = new JsonObject();
            o.addProperty("name", name);
            o.addProperty("namespace", namespace);
            o.addProperty("description", description);
            o.addProperty("schemaHint", schemaHint);
            o.addProperty("registered", registered);
            return o;
        }
    }
}
