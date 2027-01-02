package com.oalgocraft.mind.companion.debug;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import com.oalgocraft.mind.api.JsonUtil;
import java.lang.reflect.Field;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.HashMap;
import java.util.HashSet;
import java.util.IdentityHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.function.Predicate;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.core.Holder;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.nbt.CompoundTag;
import net.minecraft.resources.Identifier;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.tags.FluidTags;
import net.minecraft.util.ProblemReporter;
import net.minecraft.world.effect.MobEffect;
import net.minecraft.world.effect.MobEffectInstance;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.entity.EquipmentSlot;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.Mob;
import net.minecraft.world.entity.ai.attributes.Attribute;
import net.minecraft.world.entity.ai.attributes.AttributeInstance;
import net.minecraft.world.entity.ai.attributes.AttributeMap;
import net.minecraft.world.entity.ai.attributes.Attributes;
import net.minecraft.world.entity.ai.goal.WrappedGoal;
import net.minecraft.world.entity.item.ItemEntity;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.LightLayer;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.entity.BlockEntity;
import net.minecraft.world.level.block.entity.BlockEntityType;
import net.minecraft.world.level.block.entity.TickingBlockEntity;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.block.state.properties.Property;
import net.minecraft.world.level.chunk.LevelChunk;
import net.minecraft.world.level.chunk.LevelChunkSection;
import net.minecraft.world.level.material.FluidState;
import net.minecraft.world.level.storage.TagValueOutput;
import net.minecraft.world.phys.AABB;
import net.minecraft.world.phys.Vec3;
import net.neoforged.neoforge.capabilities.Capabilities;
import net.neoforged.neoforge.transfer.ResourceHandler;
import net.neoforged.neoforge.transfer.energy.EnergyHandler;
import net.neoforged.neoforge.transfer.fluid.FluidResource;
import net.neoforged.neoforge.transfer.item.ItemResource;

/**
 * Rich server-side world, block, entity, and area diagnostics inspector for MC 26.4 / NeoForge 26.4.
 *
 * <p>All NBT serialization is size-capped, all NeoForge capability probes handle absent or
 * throwing providers gracefully, and zero client-only classes are referenced.
 */
public final class WorldInspector {
    public static final int MAX_NBT_CHARS = 4_096;
    public static final int MAX_AREA_RADIUS = 64;
    public static final int DEFAULT_AREA_RADIUS = 16;
    public static final int MOB_SPAM_THRESHOLD = 25;
    public static final int MAX_TREE_DEPTH = 4;
    public static final int MAX_CAP_SLOTS_PREVIEW = 16;
    public static final int MAX_AREA_VERTICAL_HALF = 12;

    private static final Field BLOCK_ENTITY_TICKERS_FIELD = resolveBlockEntityTickersField();

    private static final Comparator<Map.Entry<String, Integer>> COUNT_DESC_KEY_ASC = (a, b) -> {
        int cmp = Integer.compare(b.getValue(), a.getValue());
        return cmp != 0 ? cmp : a.getKey().compareTo(b.getKey());
    };

    /**
     * Lazy MC-registry holder so pure-Java helpers run in unit tests without bootstrapping MC.
     */
    private static final class McHolders {
        static final Direction[] PROBE_FACES;
        static final List<Holder<Attribute>> CORE_ATTRIBUTES = List.of(
                Attributes.MAX_HEALTH,
                Attributes.MOVEMENT_SPEED,
                Attributes.ATTACK_DAMAGE,
                Attributes.ARMOR,
                Attributes.ARMOR_TOUGHNESS,
                Attributes.FOLLOW_RANGE,
                Attributes.KNOCKBACK_RESISTANCE,
                Attributes.FLYING_SPEED,
                Attributes.SCALE
        );
        static final Predicate<BlockState> IS_VOID_AIR = st -> st.is(Blocks.VOID_AIR);
        static final Predicate<BlockState> IS_AREA_HAZARD = st -> st.is(Blocks.VOID_AIR)
                || st.is(Blocks.FIRE)
                || st.is(Blocks.SOUL_FIRE)
                || st.is(Blocks.MAGMA_BLOCK)
                || !st.getFluidState().isEmpty();

        static {
            Direction[] vals = Direction.values();
            PROBE_FACES = new Direction[vals.length + 1];
            PROBE_FACES[0] = null;
            System.arraycopy(vals, 0, PROBE_FACES, 1, vals.length);
        }

        private McHolders() {
        }
    }

    private WorldInspector() {
    }

    // -------------------------------------------------------------------------
    // Pure-Java helpers (unit-testable without Minecraft)
    // -------------------------------------------------------------------------

    public static String extractNamespace(String id) {
        if (id == null || id.isBlank()) {
            return "unknown";
        }
        int colon = id.indexOf(':');
        return colon > 0 ? id.substring(0, colon) : "minecraft";
    }

    public static String capString(String raw, int maxChars) {
        if (raw == null) {
            return "";
        }
        if (maxChars <= 0 || raw.length() <= maxChars) {
            return raw;
        }
        return raw.substring(0, maxChars) + "... [truncated]";
    }

    public static JsonArray findMobHotspots(Map<String, Integer> entityCounts, int threshold) {
        if (entityCounts == null || entityCounts.isEmpty()) {
            return new JsonArray(0);
        }
        int effectiveThreshold = Math.max(2, threshold);
        List<Map.Entry<String, Integer>> filtered = null;
        for (Map.Entry<String, Integer> e : entityCounts.entrySet()) {
            Integer v = e.getValue();
            if (v != null && v >= effectiveThreshold) {
                if (filtered == null) {
                    filtered = new ArrayList<>(8);
                }
                filtered.add(e);
            }
        }
        if (filtered == null) {
            return new JsonArray(0);
        }
        filtered.sort(COUNT_DESC_KEY_ASC);
        JsonArray hotspots = new JsonArray(filtered.size());
        int highThreshold = effectiveThreshold * 2;
        for (int i = 0, n = filtered.size(); i < n; i++) {
            Map.Entry<String, Integer> e = filtered.get(i);
            int count = e.getValue();
            JsonObject h = new JsonObject();
            h.addProperty("type", e.getKey());
            h.addProperty("count", count);
            h.addProperty("severity", count >= highThreshold ? "HIGH" : "WARN");
            hotspots.add(h);
        }
        return hotspots;
    }

    // -------------------------------------------------------------------------
    // Block inspection
    // -------------------------------------------------------------------------

    public static JsonObject inspectBlock(ServerLevel level, BlockPos pos) {
        if (level == null || pos == null) {
            return JsonUtil.err("INVALID_ARG", "level and pos are required");
        }
        if (!level.isInWorldBounds(pos)) {
            return JsonUtil.err("OUT_OF_BOUNDS", "Block position out of world bounds: " + pos.toShortString());
        }
        if (!level.isLoaded(pos)) {
            return JsonUtil.err("UNLOADED_CHUNK", "Chunk is not loaded at " + pos.toShortString());
        }

        BlockState state = level.getBlockState(pos);
        Block block = state.getBlock();
        Identifier blockKey = BuiltInRegistries.BLOCK.getKey(block);
        String blockId = blockKey != null ? blockKey.toString() : "unknown";
        String modId = blockKey != null ? blockKey.getNamespace() : extractNamespace(blockId);

        JsonObject out = JsonUtil.ok();
        out.addProperty("reportType", "block_inspect");
        out.addProperty("dimension", level.dimension().identifier().toString());
        out.add("pos", posJson(pos));
        out.addProperty("blockId", blockId);
        out.addProperty("modId", modId);
        out.addProperty("blockClass", block.getClass().getName());
        out.addProperty("isAir", state.isAir());
        out.addProperty("hasBlockEntity", state.hasBlockEntity());

        // BlockState properties
        JsonObject props = new JsonObject();
        try {
            state.getValues().forEach(pv -> {
                Property<?> prop = pv.property();
                props.addProperty(prop.getName(), pv.valueName());
            });
        } catch (Throwable ignored) {
        }
        out.add("properties", props);

        // Physics & lighting
        try {
            out.addProperty("hardness", round2(state.getDestroySpeed(level, pos)));
        } catch (Throwable ignored) {
            out.addProperty("hardness", -1.0);
        }
        try {
            out.addProperty("lightEmission", level.getLightEmission(pos));
            out.addProperty("blockLight", level.getBrightness(LightLayer.BLOCK, pos));
            out.addProperty("skyLight", level.getBrightness(LightLayer.SKY, pos));
            out.addProperty("rawBrightness", level.getRawBrightness(pos, 0));
        } catch (Throwable ignored) {
        }

        // Fluid state
        try {
            FluidState fluid = state.getFluidState();
            if (fluid != null && !fluid.isEmpty()) {
                JsonObject fluidObj = new JsonObject();
                Identifier fk = BuiltInRegistries.FLUID.getKey(fluid.getType());
                fluidObj.addProperty("fluidId", fk != null ? fk.toString() : "unknown");
                fluidObj.addProperty("isSource", fluid.isSource());
                fluidObj.addProperty("amount", fluid.getAmount());
                fluidObj.addProperty("isLava", isLavaFluid(fluid));
                fluidObj.addProperty("isWater", isWaterFluid(fluid));
                out.add("fluid", fluidObj);
            }
        } catch (Throwable ignored) {
        }

        // Block tags
        JsonArray tags = new JsonArray();
        try {
            state.tags().map(t -> t.location().toString()).sorted().forEach(tags::add);
        } catch (Throwable ignored) {
        }
        out.add("tags", tags);

        // Redstone signal summary
        JsonObject redstone = new JsonObject();
        try {
            redstone.addProperty("bestNeighborSignal", level.getBestNeighborSignal(pos));
            redstone.addProperty("directSignalTo", level.getDirectSignalTo(pos));
            redstone.addProperty("hasNeighborSignal", level.hasNeighborSignal(pos));
            JsonObject emitted = new JsonObject();
            int maxEmitted = 0;
            for (Direction dir : Direction.values()) {
                int sig = state.getSignal(level, pos, dir);
                if (sig > 0) {
                    emitted.addProperty(dir.getName(), sig);
                    maxEmitted = Math.max(maxEmitted, sig);
                }
            }
            redstone.addProperty("maxEmittedSignal", maxEmitted);
            if (!emitted.isEmpty()) {
                redstone.add("emittedBySide", emitted);
            }
            int analog = state.getAnalogOutputSignal(level, pos, Direction.UP);
            redstone.addProperty("analogOutputSignal", analog);
        } catch (Throwable t) {
            redstone.addProperty("probeError", safeError(t));
        }
        out.add("redstone", redstone);

        // BlockEntity metadata + size-capped NBT
        BlockEntity be = level.getBlockEntity(pos);
        if (be != null) {
            JsonObject beObj = new JsonObject();
            beObj.addProperty("className", be.getClass().getName());
            Identifier beKey = BuiltInRegistries.BLOCK_ENTITY_TYPE.getKey(be.getType());
            beObj.addProperty("typeId", beKey != null ? beKey.toString() : "unknown");
            beObj.addProperty("removed", be.isRemoved());
            try {
                TagValueOutput writer = TagValueOutput.createWithContext(ProblemReporter.DISCARDING, level.registryAccess());
                be.saveWithFullMetadata(writer);
                CompoundTag tag = writer.buildResult();
                addCappedNbt(beObj, tag);
            } catch (Throwable t) {
                beObj.addProperty("nbtError", safeError(t));
            }
            out.add("blockEntity", beObj);
        }

        // NeoForge 26.4 Capabilities (Item / Fluid / Energy)
        out.add("capabilities", probeBlockCapabilities(level, pos, state, be));
        return out;
    }

    private static JsonObject probeBlockCapabilities(ServerLevel level, BlockPos pos, BlockState state, BlockEntity be) {
        JsonObject caps = new JsonObject();
        Direction[] faces = McHolders.PROBE_FACES;

        // Item handler
        for (Direction face : faces) {
            try {
                ResourceHandler<ItemResource> handler = Capabilities.Item.BLOCK.getCapability(level, pos, state, be, face);
                if (handler != null) {
                    JsonObject itemCap = new JsonObject();
                    itemCap.addProperty("face", face != null ? face.getName() : "none");
                    int size = handler.size();
                    itemCap.addProperty("slots", size);
                    int nonEmpty = 0;
                    JsonArray preview = new JsonArray();
                    for (int i = 0; i < size; i++) {
                        ItemResource res = handler.getResource(i);
                        long amt = handler.getAmountAsLong(i);
                        if (res != null && !res.isEmpty() && amt > 0L) {
                            nonEmpty++;
                            if (preview.size() < MAX_CAP_SLOTS_PREVIEW) {
                                JsonObject slot = new JsonObject();
                                slot.addProperty("slot", i);
                                Identifier ik = BuiltInRegistries.ITEM.getKey(res.getItem());
                                slot.addProperty("item", ik != null ? ik.toString() : "unknown");
                                slot.addProperty("count", amt);
                                preview.add(slot);
                            }
                        }
                    }
                    itemCap.addProperty("nonEmptySlots", nonEmpty);
                    itemCap.add("preview", preview);
                    caps.add("item", itemCap);
                    break;
                }
            } catch (Throwable ignored) {
            }
        }

        // Fluid handler
        for (Direction face : faces) {
            try {
                ResourceHandler<FluidResource> handler = Capabilities.Fluid.BLOCK.getCapability(level, pos, state, be, face);
                if (handler != null) {
                    JsonObject fluidCap = new JsonObject();
                    fluidCap.addProperty("face", face != null ? face.getName() : "none");
                    int tanks = handler.size();
                    fluidCap.addProperty("tanks", tanks);
                    long totalMb = 0L;
                    long totalCapacity = 0L;
                    JsonArray tankArr = new JsonArray();
                    for (int i = 0; i < tanks; i++) {
                        FluidResource res = handler.getResource(i);
                        long amt = handler.getAmountAsLong(i);
                        long cap = handler.getCapacityAsLong(i, res);
                        totalMb += amt;
                        totalCapacity += cap;
                        if (tankArr.size() < MAX_CAP_SLOTS_PREVIEW) {
                            JsonObject tk = new JsonObject();
                            tk.addProperty("tank", i);
                            String fluidId = "minecraft:empty";
                            if (res != null && !res.isEmpty()) {
                                Identifier fk = BuiltInRegistries.FLUID.getKey(res.getFluid());
                                fluidId = fk != null ? fk.toString() : "unknown";
                            }
                            tk.addProperty("fluid", fluidId);
                            tk.addProperty("amountMb", amt);
                            tk.addProperty("capacityMb", cap);
                            tankArr.add(tk);
                        }
                    }
                    fluidCap.addProperty("totalMb", totalMb);
                    fluidCap.addProperty("totalCapacityMb", totalCapacity);
                    fluidCap.add("preview", tankArr);
                    caps.add("fluid", fluidCap);
                    break;
                }
            } catch (Throwable ignored) {
            }
        }

        // Energy handler
        for (Direction face : faces) {
            try {
                EnergyHandler handler = Capabilities.Energy.BLOCK.getCapability(level, pos, state, be, face);
                if (handler != null) {
                    JsonObject energyCap = new JsonObject();
                    energyCap.addProperty("face", face != null ? face.getName() : "none");
                    energyCap.addProperty("stored", handler.getAmountAsLong());
                    energyCap.addProperty("capacity", handler.getCapacityAsLong());
                    caps.add("energy", energyCap);
                    break;
                }
            } catch (Throwable ignored) {
            }
        }

        return caps;
    }

    // -------------------------------------------------------------------------
    // Entity inspection
    // -------------------------------------------------------------------------

    public static JsonObject inspectEntity(Entity entity) {
        if (entity == null) {
            return JsonUtil.err("INVALID_ARG", "entity is required");
        }
        Identifier key = BuiltInRegistries.ENTITY_TYPE.getKey(entity.getType());
        String typeId = key != null ? key.toString() : "unknown";
        String modId = key != null ? key.getNamespace() : extractNamespace(typeId);

        JsonObject out = JsonUtil.ok();
        out.addProperty("reportType", "entity_inspect");
        out.addProperty("entityType", typeId);
        out.addProperty("modId", modId);
        out.addProperty("entityClass", entity.getClass().getName());
        out.addProperty("numericId", entity.getId());
        out.addProperty("uuid", entity.getUUID().toString());
        out.addProperty("displayName", entity.getDisplayName().getString());
        if (entity.getCustomName() != null) {
            out.addProperty("customName", entity.getCustomName().getString());
        }
        out.addProperty("category", entity.getType().getCategory().getName());
        out.addProperty("removed", entity.isRemoved());
        out.addProperty("onGround", entity.onGround());

        try {
            out.addProperty("dimension", entity.level().dimension().identifier().toString());
        } catch (Throwable ignored) {
        }

        JsonObject pos = new JsonObject();
        pos.addProperty("x", round3(entity.getX()));
        pos.addProperty("y", round3(entity.getY()));
        pos.addProperty("z", round3(entity.getZ()));
        out.add("pos", pos);

        Vec3 vel = entity.getDeltaMovement();
        JsonObject velObj = new JsonObject();
        velObj.addProperty("x", round4(vel.x));
        velObj.addProperty("y", round4(vel.y));
        velObj.addProperty("z", round4(vel.z));
        velObj.addProperty("speed", round4(vel.length()));
        out.add("velocity", velObj);

        JsonObject rot = new JsonObject();
        rot.addProperty("yaw", round2(entity.getYRot()));
        rot.addProperty("pitch", round2(entity.getXRot()));
        out.add("rotation", rot);

        // Scoreboard tags & EntityType tags
        JsonArray entityTags = new JsonArray();
        try {
            entity.entityTags().stream().sorted().forEach(entityTags::add);
        } catch (Throwable ignored) {
        }
        out.add("entityTags", entityTags);

        JsonArray typeTags = new JsonArray();
        try {
            entity.typeHolder().tags().map(t -> t.location().toString()).sorted().forEach(typeTags::add);
        } catch (Throwable ignored) {
        }
        out.add("typeTags", typeTags);

        if (entity instanceof LivingEntity living) {
            out.addProperty("health", round2(living.getHealth()));
            out.addProperty("maxHealth", round2(living.getMaxHealth()));
            out.addProperty("armor", living.getArmorValue());
            out.addProperty("alive", living.isAlive());

            // Attributes summary
            out.add("attributes", summarizeAttributes(living));

            // Active effects
            JsonArray effects = new JsonArray();
            try {
                for (MobEffectInstance eff : living.getActiveEffects()) {
                    JsonObject eo = new JsonObject();
                    Holder<MobEffect> holder = eff.getEffect();
                    String effId = holder.unwrapKey()
                            .map(rk -> rk.identifier().toString())
                            .orElse("unknown");
                    eo.addProperty("id", effId);
                    eo.addProperty("amplifier", eff.getAmplifier());
                    eo.addProperty("durationTicks", eff.getDuration());
                    eo.addProperty("infinite", eff.isInfiniteDuration());
                    eo.addProperty("ambient", eff.isAmbient());
                    effects.add(eo);
                }
            } catch (Throwable ignored) {
            }
            out.add("activeEffects", effects);

            // Equipment
            JsonObject equipment = new JsonObject();
            for (EquipmentSlot slot : EquipmentSlot.values()) {
                try {
                    ItemStack stack = living.getItemBySlot(slot);
                    if (stack != null && !stack.isEmpty()) {
                        JsonObject itemObj = new JsonObject();
                        Identifier ik = BuiltInRegistries.ITEM.getKey(stack.getItem());
                        itemObj.addProperty("id", ik != null ? ik.toString() : "unknown");
                        itemObj.addProperty("count", stack.getCount());
                        itemObj.addProperty("damage", stack.getDamageValue());
                        itemObj.addProperty("maxDamage", stack.getMaxDamage());
                        equipment.add(slot.getName(), itemObj);
                    }
                } catch (Throwable ignored) {
                }
            }
            out.add("equipment", equipment);
        }

        if (entity instanceof Mob mob) {
            JsonObject ai = new JsonObject();
            ai.addProperty("noAi", mob.isNoAi());
            ai.addProperty("persistent", mob.isPersistenceRequired());
            ai.addProperty("aggressive", mob.isAggressive());
            if (mob.getTarget() != null) {
                Identifier tk = BuiltInRegistries.ENTITY_TYPE.getKey(mob.getTarget().getType());
                ai.addProperty("targetType", tk != null ? tk.toString() : "unknown");
                ai.addProperty("targetUuid", mob.getTarget().getUUID().toString());
            }
            JsonArray runningGoals = new JsonArray();
            try {
                for (WrappedGoal wg : mob.goalSelector.getAvailableGoals()) {
                    if (wg.isRunning()) {
                        runningGoals.add(wg.getGoal().getClass().getSimpleName());
                    }
                }
            } catch (Throwable ignored) {
            }
            ai.add("runningGoals", runningGoals);
            ai.addProperty("registeredGoals", safeGoalCount(mob));
            out.add("ai", ai);
        }

        // Vehicle & passenger tree (cycle-safe, depth-capped)
        Entity vehicle = entity.getVehicle();
        if (vehicle != null) {
            Identifier vk = BuiltInRegistries.ENTITY_TYPE.getKey(vehicle.getType());
            out.addProperty("vehicleType", vk != null ? vk.toString() : "unknown");
            out.addProperty("vehicleUuid", vehicle.getUUID().toString());
            Set<java.util.UUID> seen = new HashSet<>();
            Entity root = entity.getRootVehicle();
            out.add("vehicleTree", buildVehicleTree(root, seen, 0));
        }
        Set<java.util.UUID> paxSeen = new HashSet<>();
        paxSeen.add(entity.getUUID());
        JsonArray passengers = new JsonArray();
        for (Entity p : entity.getPassengers()) {
            passengers.add(buildVehicleTree(p, paxSeen, 1));
        }
        out.add("passengers", passengers);

        // Size-capped NBT summary
        try {
            TagValueOutput writer = TagValueOutput.createWithContext(
                    ProblemReporter.DISCARDING,
                    entity.level().registryAccess()
            );
            entity.saveWithoutId(writer);
            addCappedNbt(out, writer.buildResult());
        } catch (Throwable t) {
            out.addProperty("nbtError", safeError(t));
        }

        // Entity capabilities (graceful if absent)
        out.add("capabilities", probeEntityCapabilities(entity));
        return out;
    }

    private static JsonObject summarizeAttributes(LivingEntity living) {
        JsonObject attrs = new JsonObject();
        try {
            AttributeMap map = living.getAttributes();
            for (Holder<Attribute> holder : McHolders.CORE_ATTRIBUTES) {
                if (map.hasAttribute(holder)) {
                    AttributeInstance inst = map.getInstance(holder);
                    if (inst != null) {
                        String key = holder.unwrapKey()
                                .map(rk -> rk.identifier().getPath())
                                .orElse("attr");
                        JsonObject ao = new JsonObject();
                        ao.addProperty("base", round3(inst.getBaseValue()));
                        ao.addProperty("value", round3(inst.getValue()));
                        if (!inst.getModifiers().isEmpty()) {
                            ao.addProperty("modifiers", inst.getModifiers().size());
                        }
                        attrs.add(key, ao);
                    }
                }
            }
        } catch (Throwable ignored) {
        }
        return attrs;
    }

    private static JsonObject buildVehicleTree(Entity node, Set<java.util.UUID> seen, int depth) {
        JsonObject o = new JsonObject();
        if (node == null) {
            return o;
        }
        Identifier key = BuiltInRegistries.ENTITY_TYPE.getKey(node.getType());
        o.addProperty("type", key != null ? key.toString() : "unknown");
        o.addProperty("uuid", node.getUUID().toString());
        if (depth >= MAX_TREE_DEPTH || !seen.add(node.getUUID())) {
            o.addProperty("truncated", true);
            return o;
        }
        List<Entity> pax = node.getPassengers();
        if (!pax.isEmpty()) {
            JsonArray arr = new JsonArray();
            for (Entity child : pax) {
                arr.add(buildVehicleTree(child, seen, depth + 1));
            }
            o.add("passengers", arr);
        }
        return o;
    }

    private static JsonObject probeEntityCapabilities(Entity entity) {
        JsonObject caps = new JsonObject();
        try {
            ResourceHandler<ItemResource> itemHandler = Capabilities.Item.ENTITY.getCapability(entity, null);
            if (itemHandler == null) {
                itemHandler = Capabilities.Item.ENTITY_AUTOMATION.getCapability(entity, Direction.UP);
            }
            if (itemHandler != null) {
                JsonObject itemObj = new JsonObject();
                itemObj.addProperty("slots", itemHandler.size());
                caps.add("item", itemObj);
            }
        } catch (Throwable ignored) {
        }
        try {
            ResourceHandler<FluidResource> fluidHandler = Capabilities.Fluid.ENTITY.getCapability(entity, Direction.UP);
            if (fluidHandler != null) {
                JsonObject fluidObj = new JsonObject();
                fluidObj.addProperty("tanks", fluidHandler.size());
                caps.add("fluid", fluidObj);
            }
        } catch (Throwable ignored) {
        }
        try {
            EnergyHandler energyHandler = Capabilities.Energy.ENTITY.getCapability(entity, Direction.UP);
            if (energyHandler != null) {
                JsonObject energyObj = new JsonObject();
                energyObj.addProperty("stored", energyHandler.getAmountAsLong());
                energyObj.addProperty("capacity", energyHandler.getCapacityAsLong());
                caps.add("energy", energyObj);
            }
        } catch (Throwable ignored) {
        }
        return caps;
    }

    // -------------------------------------------------------------------------
    // Area inspection
    // -------------------------------------------------------------------------

    public static JsonObject inspectArea(ServerLevel level, BlockPos center, int radius) {
        if (level == null || center == null) {
            return JsonUtil.err("INVALID_ARG", "level and center are required");
        }
        int r = Math.max(1, Math.min(MAX_AREA_RADIUS, radius <= 0 ? DEFAULT_AREA_RADIUS : radius));
        AABB box = new AABB(
                center.getX() - r, Math.max(level.getMinY(), center.getY() - r), center.getZ() - r,
                center.getX() + r + 1, Math.min(level.getMaxY() + 1, center.getY() + r + 1), center.getZ() + r + 1
        );

        Map<String, Integer> entityCounts = new HashMap<>();
        Map<EntityType<?>, String> entityTypeIds = new IdentityHashMap<>(32);
        int totalEntities = 0;
        int droppedItemEntities = 0;
        int droppedItemStacksTotal = 0;
        try {
            List<Entity> entities = level.getEntities((Entity) null, box, e -> e != null && !e.isRemoved());
            for (int i = 0, n = entities.size(); i < n; i++) {
                Entity e = entities.get(i);
                totalEntities++;
                EntityType<?> et = e.getType();
                String typeId = entityTypeIds.get(et);
                if (typeId == null) {
                    Identifier key = BuiltInRegistries.ENTITY_TYPE.getKey(et);
                    typeId = key != null ? key.toString() : "unknown";
                    entityTypeIds.put(et, typeId);
                }
                entityCounts.merge(typeId, 1, Integer::sum);
                if (e instanceof ItemEntity ie) {
                    droppedItemEntities++;
                    droppedItemStacksTotal += Math.max(1, ie.getItem().getCount());
                }
            }
        } catch (Throwable ignored) {
        }

        JsonObject entitiesByType = sortCountsJson(entityCounts, 32);
        JsonArray mobHotspots = findMobHotspots(entityCounts, MOB_SPAM_THRESHOLD);

        // Ticking BlockEntities in area (fallback: loaded chunk BEs in bounding chunks)
        Map<String, Integer> tickingBeByType = countTickingBlockEntitiesInArea(level, center, r);
        int tickingBeTotal = 0;
        for (int v : tickingBeByType.values()) {
            tickingBeTotal += v;
        }

        // Loaded chunks count in level + chunks overlapping area
        int loadedChunksLevel = 0;
        try {
            loadedChunksLevel = level.getChunkSource().getLoadedChunksCount();
        } catch (Throwable ignored) {
        }
        int centerX = center.getX();
        int centerY = center.getY();
        int centerZ = center.getZ();
        int minCx = (centerX - r) >> 4;
        int maxCx = (centerX + r) >> 4;
        int minCz = (centerZ - r) >> 4;
        int maxCz = (centerZ + r) >> 4;
        int areaChunksLoaded = 0;
        int areaBlockEntitiesTotal = 0;
        Map<String, Integer> areaBeByType = new HashMap<>();
        Map<BlockEntityType<?>, String> beTypeIds = new IdentityHashMap<>(32);
        for (int cx = minCx; cx <= maxCx; cx++) {
            for (int cz = minCz; cz <= maxCz; cz++) {
                LevelChunk chunk = level.getChunkSource().getChunkNow(cx, cz);
                if (chunk == null) {
                    continue;
                }
                areaChunksLoaded++;
                for (Map.Entry<BlockPos, BlockEntity> en : chunk.getBlockEntities().entrySet()) {
                    BlockPos bp = en.getKey();
                    if (Math.abs(bp.getX() - centerX) <= r
                            && Math.abs(bp.getZ() - centerZ) <= r
                            && Math.abs(bp.getY() - centerY) <= r) {
                        areaBlockEntitiesTotal++;
                        BlockEntityType<?> bet = en.getValue().getType();
                        String beId = beTypeIds.get(bet);
                        if (beId == null) {
                            Identifier beKey = BuiltInRegistries.BLOCK_ENTITY_TYPE.getKey(bet);
                            beId = beKey != null ? beKey.toString() : "unknown";
                            beTypeIds.put(bet, beId);
                        }
                        areaBeByType.merge(beId, 1, Integer::sum);
                    }
                }
            }
        }

        // Direct chunk-section hazard scan with palette-level fast skipping so large radii stay fast at 20 TPS
        int scanR = Math.min(r, 16);
        int scanY = Math.min(r, MAX_AREA_VERTICAL_HALF);
        int minX = centerX - scanR;
        int maxX = centerX + scanR;
        int minY = Math.max(level.getMinY(), centerY - scanY);
        int maxY = Math.min(level.getMaxY(), centerY + scanY);
        int minZ = centerZ - scanR;
        int maxZ = centerZ + scanR;
        int lavaCount = 0;
        int waterCount = 0;
        int fireCount = 0;
        int magmaCount = 0;
        int voidAirCount = 0;

        int minScanCx = minX >> 4;
        int maxScanCx = maxX >> 4;
        int minScanCz = minZ >> 4;
        int maxScanCz = maxZ >> 4;
        int minSectionY = level.getMinSectionY();
        int minSecIdx = (minY >> 4) - minSectionY;
        int maxSecIdx = (maxY >> 4) - minSectionY;

        for (int cx = minScanCx; cx <= maxScanCx; cx++) {
            int xStart = Math.max(minX, cx << 4);
            int xEnd = Math.min(maxX, (cx << 4) + 15);
            int lxStart = xStart & 15;
            int lxEnd = xEnd & 15;
            for (int cz = minScanCz; cz <= maxScanCz; cz++) {
                LevelChunk chunk = level.getChunkSource().getChunkNow(cx, cz);
                if (chunk == null) {
                    continue;
                }
                LevelChunkSection[] sections = chunk.getSections();
                if (sections == null || sections.length == 0) {
                    continue;
                }
                int zStart = Math.max(minZ, cz << 4);
                int zEnd = Math.min(maxZ, (cz << 4) + 15);
                int lzStart = zStart & 15;
                int lzEnd = zEnd & 15;

                int sStart = Math.max(0, minSecIdx);
                int sEnd = Math.min(sections.length - 1, maxSecIdx);
                for (int sIdx = sStart; sIdx <= sEnd; sIdx++) {
                    LevelChunkSection sec = sections[sIdx];
                    if (sec == null) {
                        continue;
                    }
                    boolean onlyAir = sec.hasOnlyAir();
                    if (onlyAir) {
                        if (!sec.maybeHas(McHolders.IS_VOID_AIR)) {
                            continue;
                        }
                    } else if (!sec.hasFluid() && !sec.maybeHas(McHolders.IS_AREA_HAZARD)) {
                        continue;
                    }

                    int secBaseY = (minSectionY + sIdx) << 4;
                    int lyStart = Math.max(minY, secBaseY) & 15;
                    int lyEnd = Math.min(maxY, secBaseY + 15) & 15;

                    if (onlyAir) {
                        for (int ly = lyStart; ly <= lyEnd; ly++) {
                            for (int lz = lzStart; lz <= lzEnd; lz++) {
                                for (int lx = lxStart; lx <= lxEnd; lx++) {
                                    if (sec.getBlockState(lx, ly, lz).is(Blocks.VOID_AIR)) {
                                        voidAirCount++;
                                    }
                                }
                            }
                        }
                    } else {
                        boolean hasFluid = sec.hasFluid();
                        for (int ly = lyStart; ly <= lyEnd; ly++) {
                            for (int lz = lzStart; lz <= lzEnd; lz++) {
                                for (int lx = lxStart; lx <= lxEnd; lx++) {
                                    BlockState st = sec.getBlockState(lx, ly, lz);
                                    if (st.is(Blocks.VOID_AIR)) {
                                        voidAirCount++;
                                        continue;
                                    }
                                    if (st.isAir()) {
                                        continue;
                                    }
                                    if (st.is(Blocks.FIRE) || st.is(Blocks.SOUL_FIRE)) {
                                        fireCount++;
                                    } else if (st.is(Blocks.MAGMA_BLOCK)) {
                                        magmaCount++;
                                    }
                                    if (hasFluid) {
                                        FluidState fs = st.getFluidState();
                                        if (!fs.isEmpty()) {
                                            if (isLavaFluid(fs)) {
                                                lavaCount++;
                                            } else if (isWaterFluid(fs)) {
                                                waterCount++;
                                            }
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }

        JsonObject hazards = new JsonObject();
        hazards.addProperty("scanRadiusXZ", scanR);
        hazards.addProperty("scanRadiusY", scanY);
        hazards.addProperty("lava", lavaCount);
        hazards.addProperty("water", waterCount);
        hazards.addProperty("fire", fireCount);
        hazards.addProperty("magma", magmaCount);
        hazards.addProperty("voidAir", voidAirCount);

        JsonObject out = JsonUtil.ok();
        out.addProperty("reportType", "area_inspect");
        out.addProperty("dimension", level.dimension().identifier().toString());
        out.add("center", posJson(center));
        out.addProperty("radius", r);
        out.addProperty("totalEntities", totalEntities);
        out.add("entitiesByType", entitiesByType);
        out.add("mobHotspots", mobHotspots);
        out.addProperty("droppedItems", droppedItemEntities);
        out.addProperty("droppedItemTotalCount", droppedItemStacksTotal);
        out.addProperty("tickingBlockEntitiesInArea", tickingBeTotal > 0 ? tickingBeTotal : areaBlockEntitiesTotal);
        out.add("tickingBlockEntitiesByType", sortCountsJson(tickingBeByType.isEmpty() ? areaBeByType : tickingBeByType, 24));
        out.addProperty("blockEntitiesInArea", areaBlockEntitiesTotal);
        out.addProperty("loadedChunks", loadedChunksLevel);
        out.addProperty("loadedChunksInArea", areaChunksLoaded);
        out.add("hazards", hazards);
        return out;
    }

    @SuppressWarnings("unchecked")
    private static Map<String, Integer> countTickingBlockEntitiesInArea(ServerLevel level, BlockPos center, int radius) {
        Map<String, Integer> counts = new HashMap<>();
        if (BLOCK_ENTITY_TICKERS_FIELD == null) {
            return counts;
        }
        try {
            Object raw = BLOCK_ENTITY_TICKERS_FIELD.get(level);
            if (raw instanceof List<?> list) {
                for (Object item : list) {
                    if (item instanceof TickingBlockEntity tbe && !tbe.isRemoved()) {
                        BlockPos bp = tbe.getPos();
                        if (bp != null
                                && Math.abs(bp.getX() - center.getX()) <= radius
                                && Math.abs(bp.getY() - center.getY()) <= radius
                                && Math.abs(bp.getZ() - center.getZ()) <= radius) {
                            String type = tbe.getType() != null ? tbe.getType() : "unknown";
                            counts.merge(type, 1, Integer::sum);
                        }
                    }
                }
            }
        } catch (Throwable ignored) {
        }
        return counts;
    }

    private static void addCappedNbt(JsonObject target, CompoundTag tag) {
        if (tag == null) {
            return;
        }
        String raw = tag.toString();
        boolean truncated = raw.length() > MAX_NBT_CHARS;
        target.addProperty("nbtSizeChars", raw.length());
        target.addProperty("nbtTruncated", truncated);
        target.addProperty("nbt", capString(raw, MAX_NBT_CHARS));
    }

    private static JsonObject posJson(BlockPos pos) {
        JsonObject o = new JsonObject();
        o.addProperty("x", pos.getX());
        o.addProperty("y", pos.getY());
        o.addProperty("z", pos.getZ());
        return o;
    }

    private static JsonObject sortCountsJson(Map<String, Integer> counts, int limit) {
        JsonObject out = new JsonObject();
        if (counts == null || counts.isEmpty() || limit <= 0) {
            return out;
        }
        List<Map.Entry<String, Integer>> entries = new ArrayList<>(counts.entrySet());
        entries.sort(COUNT_DESC_KEY_ASC);
        int cap = Math.min(limit, entries.size());
        for (int i = 0; i < cap; i++) {
            Map.Entry<String, Integer> en = entries.get(i);
            out.addProperty(en.getKey(), en.getValue());
        }
        return out;
    }

    private static int safeGoalCount(Mob mob) {
        try {
            return mob.goalSelector.getAvailableGoals().size();
        } catch (Throwable ignored) {
            return 0;
        }
    }

    private static Field resolveBlockEntityTickersField() {
        try {
            Field f = Level.class.getDeclaredField("blockEntityTickers");
            f.setAccessible(true);
            return f;
        } catch (Throwable ignored) {
            return null;
        }
    }

    @SuppressWarnings("deprecation")
    private static boolean isLavaFluid(FluidState fluid) {
        return fluid.is(FluidTags.LAVA);
    }

    @SuppressWarnings("deprecation")
    private static boolean isWaterFluid(FluidState fluid) {
        return fluid.is(FluidTags.WATER);
    }

    private static String safeError(Throwable t) {
        return t.getClass().getSimpleName() + ": " + (t.getMessage() != null ? t.getMessage() : "");
    }

    private static double round2(double v) {
        return Double.isFinite(v) ? Math.round(v * 100.0) / 100.0 : 0.0;
    }

    private static double round3(double v) {
        return Double.isFinite(v) ? Math.round(v * 1000.0) / 1000.0 : 0.0;
    }

    private static double round4(double v) {
        return Double.isFinite(v) ? Math.round(v * 10000.0) / 10000.0 : 0.0;
    }
}
