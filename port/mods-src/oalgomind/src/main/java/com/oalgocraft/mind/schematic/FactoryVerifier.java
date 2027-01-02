package com.oalgocraft.mind.schematic;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonNull;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.google.gson.JsonPrimitive;
import com.oalgocraft.mind.api.FactoryCheckSpec;
import com.oalgocraft.mind.api.JsonUtil;
import com.oalgocraft.mind.api.MindContext;
import com.oalgocraft.mind.api.MindTask;
import com.oalgocraft.mind.api.RpcHandler;
import com.oalgocraft.mind.api.SchematicSpec;
import com.oalgocraft.mind.api.SchematicSpec.BlockEntry;
import com.oalgocraft.mind.schematic.NbtSchematicParser.CompactBlockList;
import java.io.IOException;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.io.Reader;
import java.lang.reflect.Method;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collections;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Optional;
import java.util.Set;
import java.util.UUID;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicReference;
import java.util.function.Supplier;
import net.minecraft.client.Minecraft;
import net.minecraft.client.multiplayer.ClientLevel;
import net.minecraft.client.server.IntegratedServer;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.nbt.ByteArrayTag;
import net.minecraft.nbt.CompoundTag;
import net.minecraft.nbt.IntArrayTag;
import net.minecraft.nbt.ListTag;
import net.minecraft.nbt.LongArrayTag;
import net.minecraft.nbt.NumericTag;
import net.minecraft.nbt.StringTag;
import net.minecraft.nbt.Tag;
import net.minecraft.resources.Identifier;
import net.minecraft.resources.ResourceKey;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.entity.BlockEntity;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.block.state.properties.Property;
import net.neoforged.neoforge.capabilities.Capabilities;
import net.neoforged.neoforge.transfer.ResourceHandler;
import net.neoforged.neoforge.transfer.energy.EnergyHandler;
import net.neoforged.neoforge.transfer.fluid.FluidResource;
import net.neoforged.neoforge.transfer.item.ItemResource;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * Strict ZERO-FAKE-PASS tech factory production verifier for OalgoCraft MC 26.4.
 *
 * <p>All proof evaluation logic in {@link #evaluateProof} is pure Java (zero Minecraft
 * classloading) so unit tests can verify every proof type headless. Live Minecraft and
 * NeoForge Transfer API calls are isolated inside {@link LiveWorldBridge}.
 *
 * <p>Registers RPCs:
 * <ul>
 *   <li>{@code factory.snapshot} — authoritative NBT + Transfer API snapshot at {@code (x,y,z)}</li>
 *   <li>{@code factory.verify} — BEFORE &rarr; wait N ticks &rarr; AFTER strict proof &amp; optional GUI check</li>
 *   <li>{@code factory.load_manifest} — loads {@code manifest_part1.json} + {@code manifest_part2.json}</li>
 * </ul>
 */
public final class FactoryVerifier {
    private static final Logger LOG = LoggerFactory.getLogger("oalgomind.factory_verifier");

    public static final double KINETIC_SPEED_EPS = 0.01;
    public static final int DEFAULT_WAIT_TICKS = 40;
    public static final int MAX_WAIT_TICKS = 1200;
    public static final int MAX_NBT_DEPTH = 12;
    public static final int MAX_NBT_NODES = 4096;
    public static final int MAX_ARRAY_PREVIEW = 256;
    private static final long SNAPSHOT_TIMEOUT_MS = 8000L;

    private static final String[] MULTIBLOCK_BOOL_KEYS = {
            "formed", "Formed", "FORMED", "assembled", "Assembled", "ASSEMBLED",
            "complete", "Complete", "isFormed", "IsFormed",
            "isAssembled", "IsAssembled", "mb_formed", "in_structure",
            "coreValid", "core_valid", "stabilizersValid", "stabilizers_valid",
            "structureValid", "structure_valid", "coreActive"
    };

    private static final String[] MULTIBLOCK_OBJ_KEYS = {
            "ie_mb", "multiblockData", "multiblock", "structure"
    };

    private static final String[] KINETIC_KEYS = {
            "Speed", "speed", "rpm", "RPM", "angularSpeed"
    };

    private static final String[] ME_FLAG_KEYS = {
            "online", "isOnline", "ae2_online", "ae2Online", "powered", "isPowered", "hasChannel"
    };

    private static final String[] ME_NUMERIC_KEYS = {
            "storedPower", "StoredPower", "stored_power",
            "internalCurrentPower", "currentPower",
            "onlineChannels", "channels", "usedChannels", "ae2Power",
            "energy", "Energy", "fe", "FE", "rf", "RF", "stored", "Stored"
    };

    private static final String[] ENERGY_KEYS = {
            "Energy", "energy", "fe", "FE", "rf", "RF",
            "stored", "Stored", "energyStored", "EnergyStored",
            "energy_stored", "STORED_ENERGY", "stored_energy", "energy_buffer",
            "op", "OP", "forgeEnergy", "ForgeEnergy", "buffer"
    };

    private static final String[] ITEM_CONTAINER_KEYS = {
            "Items", "items", "inv", "Inv", "inventory", "Inventory",
            "Contents", "contents", "stacks", "Stacks",
            "output", "Output", "OutputItems", "OutputInventory", "InputInventory",
            "outputInventory", "outputInv", "OutputBuffer", "HeldItem",
            "invHandler", "inventoryHandler", "diskInventory", "meltingInventory",
            "itemHandler", "ItemHandler"
    };

    private static final String[] FLUID_CONTAINER_KEYS = {
            "FluidTanks", "fluidTanks", "fluid_tanks", "OutputTanks", "InputTanks",
            "Tanks", "tanks", "tank", "Tank", "TankContent", "tankContent",
            "FLUID_CONTENTS", "fluid_contents",
            "Fluids", "fluids", "Fluid", "fluid", "fluidStorage", "fluidHandler",
            "outputTank", "outputFluid", "output_fluid", "inputFluid", "input_fluid",
            "alloyTank", "latex", "latexTank", "LatexTank"
    };

    private static final String[] FLUID_SCALAR_FALLBACK_KEYS = {
            "amount", "Amount", "mb", "mB"
    };

    private static final String[] PRESSURE_KEYS = {
            "Air", "air", "airBuffer", "airAmount", "AirAmount", "currentAir",
            "pressure", "Pressure", "currentPressure", "current_pressure", "psi", "bar"
    };

    private static final String[] NEUTRON_PROGRESS_KEYS = {
            "progress", "Progress"
    };

    private static final String[] MULTIBLOCK_PROP_KEYS = {
            "assembled", "formed", "complete", "in_structure"
    };

    private static final String[] CAP_ENERGY_KEYS = {
            "amount", "maxAmount", "stored", "energy"
    };

    private static final String[] SIDE_ENERGY_KEYS = {
            "amount", "stored", "energy", "value"
    };

    private static final String[] MEK_ENERGY_KEYS = {
            "EnergyContainers", "energy_containers"
    };

    private static final String[] NESTED_ENERGY_PATHS = {
            "EnergyStorage.EnergyStored", "EnergyStorage.energy",
            "energyStorage.energy", "energyStorage.energyStored",
            "energy_storage.energy", "energy.stored", "energy.amount",
            "energy_container.stored", "energyContainer.stored", "buffer.energy",
            "opStorage.energy", "opStorage.energyStored", "opStorage.op", "opStorage.stored",
            "forgeEnergy.energy",
            "zcvase_payload.multiblockData.energyStored", "zcvase_payload.multiblockData.energy"
    };

    private static final String[][] NESTED_ENERGY_SEGMENTS = preSplitPaths(NESTED_ENERGY_PATHS);

    private static final String[] ITEM_WRAPPER_KEYS = {
            "Stack", "stack", "Item", "item"
    };

    private static final String[] TITANIUM_FLUID_KEYS = {
            "tank", "latex", "water", "inputFluid", "outputFluid"
    };

    private static final String[] FLUID_WRAPPER_KEYS = {
            "TankContent", "tankContent"
    };

    private static final String[] CAP_SIDE_NAMES = {
            "null", "down", "up", "north", "south", "east", "west"
    };

    private static final String[] NESTED_PRESSURE_PATHS = {
            "AirHandler.Air", "AirHandler.air",
            "airHandler.Air", "airHandler.air",
            "AirHandler.Pressure", "AirHandler.pressure",
            "airHandler.Pressure", "airHandler.pressure",
            "pnc.Air", "pnc.air",
            "pnc.Pressure", "pnc.pressure"
    };

    private static final String[][] NESTED_PRESSURE_SEGMENTS = preSplitPaths(NESTED_PRESSURE_PATHS);

    private static final String[] PATH_NETWORK_SPEED = {"Network", "Speed"};
    private static final String[] PATH_KINETIC_SPEED = {"kinetic", "speed"};
    private static final String[] PATH_ZCVASE_MULTIBLOCK = {"zcvase_payload", "multiblockData"};

    private static final JsonObject EMPTY_JSON = new JsonObject();

    private static final Set<String> AIR_IDS = Set.of(
            "", "air", "minecraft:air", "minecraft:cave_air", "minecraft:void_air"
    );

    private static String[][] preSplitPaths(String[] paths) {
        String[][] out = new String[paths.length][];
        for (int i = 0; i < paths.length; i++) {
            out[i] = paths[i].split("\\.");
        }
        return out;
    }

    private final MindContext context;
    private final AtomicReference<ManifestBundle> cachedManifest = new AtomicReference<>();

    public FactoryVerifier() {
        this(MindContext.get(), true);
    }

    public FactoryVerifier(MindContext context) {
        this(context, true);
    }

    public FactoryVerifier(MindContext context, boolean registerInContext) {
        if (context == null) {
            throw new IllegalArgumentException("MindContext must not be null");
        }
        this.context = context;
        if (registerInContext) {
            register();
        }
    }

    public static FactoryVerifier registerDefaults(MindContext context) {
        return new FactoryVerifier(context, true);
    }

    public void register() {
        context.registerService(FactoryVerifier.class, this);
        context.registerRpc("factory.snapshot", this::rpcSnapshot);
        context.registerRpc("factory.verify", this::rpcVerify);
        context.registerRpc("factory.load_manifest", this::rpcLoadManifest);
    }

    // -------------------------------------------------------------------------
    // Pure static proof evaluator (zero Minecraft classloading)
    // -------------------------------------------------------------------------

    /** Convenience overload evaluating a {@link FactoryCheckSpec} strictly. */
    public static JsonObject evaluateProof(FactoryCheckSpec spec, JsonObject beforeData, JsonObject afterData) {
        if (spec == null) {
            return proofResult(false, "", "increase", "", "", null, null, null,
                    "none", "Check spec is null", new JsonObject());
        }
        return evaluateProof(spec.proofType(), beforeData, afterData,
                spec.nbtPath(), spec.expectedItem(), spec.direction());
    }

    /**
     * Strict ZERO-FAKE-PASS proof evaluator. Pure static and unit-testable without booting MC.
     */
    public static JsonObject evaluateProof(
            String proofType,
            JsonObject beforeData,
            JsonObject afterData,
            String nbtPath,
            String expectedItem,
            String direction
    ) {
        return evaluateProof(proofType, beforeData, afterData, nbtPath, expectedItem, direction, "", 0.0);
    }

    /**
     * Extended proof evaluator supporting optional {@code blockstateCheck} (e.g.
     * {@code "ae2:controller[state=online]"}) and opt-in {@code allowEquilibratedMin} (disabled
     * whenever {@code <= 0}).
     */
    public static JsonObject evaluateProof(
            String proofType,
            JsonObject beforeData,
            JsonObject afterData,
            String nbtPath,
            String expectedItem,
            String direction,
            String blockstateCheck,
            double allowEquilibratedMin
    ) {
        String type = normLower(proofType);
        String dir = normalizeDirection(direction);
        String path = nbtPath != null ? nbtPath.trim() : "";
        String expected = expectedItem != null ? expectedItem.trim() : "";
        String bsCheck = blockstateCheck != null ? blockstateCheck.trim() : "";

        if (afterData == null) {
            return proofResult(false, type, dir, path, expected, null, null, null,
                    "none", "afterData is null", new JsonObject());
        }

        if (dir == null) {
            return proofResult(false, type, direction != null ? direction : "", path, expected,
                    null, null, null, "none",
                    "Invalid direction '" + direction + "' (expected increase/drain)", new JsonObject());
        }

        // Strict snapshot validity guards (never mask snapshot errors, unloaded chunks, or air/void_air).
        if (afterData.has("ok") && !JsonUtil.getBool(afterData, "ok", true)) {
            String errMsg = JsonUtil.getString(afterData, "error", JsonUtil.getString(afterData, "message", "afterData snapshot failed"));
            JsonObject d = new JsonObject();
            d.addProperty("snapshotOk", false);
            return proofResult(false, type, dir, path, expected, null, null, null,
                    "snapshot", "afterData snapshot error: " + errMsg, d);
        }
        if (afterData.has("loaded") && !JsonUtil.getBool(afterData, "loaded", true)) {
            JsonObject d = new JsonObject();
            d.addProperty("loaded", false);
            return proofResult(false, type, dir, path, expected, null, 0.0, null,
                    "blockstate", "Chunk at target position is not loaded", d);
        }
        if (!"block_exists".equals(type) && afterData.has("blockId")) {
            String afterBlockId = extractBlockId(afterData);
            if (AIR_IDS.contains(normLower(afterBlockId))) {
                JsonObject d = new JsonObject();
                d.addProperty("blockId", afterBlockId);
                return proofResult(false, type, dir, path, expected, null, 0.0, null,
                        "blockstate", "Target block is air or missing (got '" + afterBlockId + "')", d);
            }
        }

        JsonObject result = switch (type) {
            case "kinetic" -> evalKinetic(beforeData, afterData, path, expected, dir);
            case "multiblock" -> evalMultiblock(beforeData, afterData, path, expected, dir, bsCheck);
            case "me_online" -> evalMeOnline(beforeData, afterData, path, expected, dir, bsCheck);
            case "item_delta" -> evalItemDelta(beforeData, afterData, path, expected, dir);
            case "energy_delta" -> evalEnergyDelta(beforeData, afterData, path, expected, dir, allowEquilibratedMin);
            case "fluid_delta" -> evalFluidDelta(beforeData, afterData, path, expected, dir);
            case "pressure" -> evalPressure(beforeData, afterData, path, expected, dir, allowEquilibratedMin);
            case "block_exists" -> evalBlockExists(afterData, path, expected, dir, bsCheck);
            default -> proofResult(false, type, dir, path, expected, null, null, null,
                    "none", "Unknown proof_type: " + proofType, new JsonObject());
        };
        attachSnapshotDiagnostics(result, beforeData, afterData);
        return result;
    }

    private static JsonObject evalKinetic(
            JsonObject beforeData, JsonObject afterData, String path, String expected, String dir) {
        JsonObject afterNbt = extractNbtView(afterData);
        JsonObject beforeNbt = extractNbtView(beforeData);

        Double afterSpeed = extractKineticSpeed(afterData, afterNbt, path);
        Double beforeSpeed = beforeData != null ? extractKineticSpeed(beforeData, beforeNbt, path) : null;

        JsonObject details = new JsonObject();
        if (afterSpeed == null || !Double.isFinite(afterSpeed)) {
            return proofResult(false, "kinetic", dir, path, expected, beforeSpeed, null, null,
                    "nbt", "No finite Speed/RPM value found in afterData", details);
        }
        double absSpeed = Math.abs(afterSpeed);
        details.addProperty("absSpeed", absSpeed);
        details.addProperty("threshold", KINETIC_SPEED_EPS);
        Double delta = (beforeSpeed != null && Double.isFinite(beforeSpeed)) ? (afterSpeed - beforeSpeed) : null;
        boolean pass = absSpeed > KINETIC_SPEED_EPS;
        String reason = pass
                ? String.format(Locale.ROOT, "|Speed|=%.4f > %.2f (speed=%.4f)", absSpeed, KINETIC_SPEED_EPS, afterSpeed)
                : String.format(Locale.ROOT, "|Speed|=%.4f <= %.2f", absSpeed, KINETIC_SPEED_EPS);
        return proofResult(pass, "kinetic", dir, path, expected, beforeSpeed, afterSpeed, delta,
                "nbt", reason, details);
    }

    private static Double extractKineticSpeed(JsonObject snap, JsonObject nbt, String path) {
        if (!path.isEmpty()) {
            JsonElement el = queryEither(nbt, snap, path);
            return asFiniteDouble(el);
        }
        for (String key : KINETIC_KEYS) {
            Double v = asFiniteDouble(nbt.get(key));
            if (v != null) return v;
            v = asFiniteDouble(snap.get(key));
            if (v != null) return v;
        }
        Double nested = findExactKeyNumberRecursive(nbt, KINETIC_KEYS, 3);
        if (nested != null) return nested;
        // Common nested Create keys
        JsonElement net = querySimplePath(nbt, PATH_NETWORK_SPEED);
        Double netSpeed = asFiniteDouble(net);
        if (netSpeed != null) return netSpeed;
        return asFiniteDouble(querySimplePath(snap, PATH_KINETIC_SPEED));
    }

    private static JsonObject evalMultiblock(
            JsonObject beforeData, JsonObject afterData, String path, String expected, String dir, String bsCheck) {
        JsonObject details = new JsonObject();
        JsonObject afterNbt = extractNbtView(afterData);

        if (!bsCheck.isEmpty()) {
            BlockStateMatch bs = checkBlockState(afterData, bsCheck);
            details.addProperty("blockstateCheck", bsCheck);
            details.addProperty("blockstateMatched", bs.matched);
            details.addProperty("blockstateReason", bs.reason);
            if (!bs.matched) {
                return proofResult(false, "multiblock", dir, path, expected, null, 0.0, null,
                        "blockstate", "blockstate_check failed: " + bs.reason, details);
            }
            return proofResult(true, "multiblock", dir, path, expected, null, 1.0, null,
                    "blockstate", "blockstate_check matched: " + bsCheck, details);
        }

        JsonObject props = extractProperties(afterData);

        if (!path.isEmpty()) {
            JsonElement el = queryEither(afterNbt, afterData, path);
            if (isIeDummyPart(afterNbt, props) && normLower(path).contains("ie_mb")) {
                details.addProperty("ieDummyRejected", true);
                return proofResult(false, "multiblock", dir, path, expected, null, 0.0, null,
                        "nbt", "IE multiblock part is a dummy (multiblockslave=true or *_dummy); master required", details);
            }
            Boolean flag = evaluateMultiblockElement(el);
            details.addProperty("matchedKey", path);
            boolean pass = Boolean.TRUE.equals(flag);
            return proofResult(pass, "multiblock", dir, path, expected, null, pass ? 1.0 : 0.0, null,
                    "nbt", pass ? "Multiblock flag at '" + path + "' is formed/true"
                            : "Multiblock flag at '" + path + "' is absent or false", details);
        }

        // Check ZeroCore2 / live reflective multiblock snapshot telemetry (strict: explicit false fails!)
        JsonObject rootMb = getObject(afterData, "multiblock");
        if (rootMb != null) {
            if (rootMb.has("assembled")) {
                Boolean asm = asStrictTruthyFlag(rootMb.get("assembled"));
                details.addProperty("multiblock.provider", JsonUtil.getString(rootMb, "provider", "unknown"));
                details.addProperty("multiblock.assembled", String.valueOf(asm));
                if (Boolean.TRUE.equals(asm)) {
                    return proofResult(true, "multiblock", dir, path, expected, null, 1.0, null,
                            "multiblock", "Live multiblock provider '" + JsonUtil.getString(rootMb, "provider", "unknown") + "' reports assembled=true", details);
                }
                if (Boolean.FALSE.equals(asm)) {
                    return proofResult(false, "multiblock", dir, path, expected, null, 0.0, null,
                            "multiblock", "Live multiblock provider '" + JsonUtil.getString(rootMb, "provider", "unknown") + "' reports assembled=false", details);
                }
            }
        }

        // Check block properties (e.g. assembled=true, formed=true, complete=true, in_structure=true)
        for (String propKey : MULTIBLOCK_PROP_KEYS) {
            if (props.has(propKey)) {
                String pv = normLower(asString(props.get(propKey)));
                details.addProperty("property." + propKey, pv);
                if ("true".equals(pv) || "1".equals(pv)) {
                    return proofResult(true, "multiblock", dir, path, expected, null, 1.0, null,
                            "blockstate", "Block property " + propKey + "=" + pv, details);
                }
            }
        }

        // Draconic Evolution Energy Core: formed strictly when (coreValid && stabilizersValid) || active == true
        // (do NOT broaden 'active' to unrelated machines/blocks!).
        if (matchesResourceId(extractBlockId(afterData), "draconicevolution:energy_core")) {
            Boolean coreValid = firstStrictFlag(afterNbt, afterData, "coreValid", "core_valid");
            Boolean stabValid = firstStrictFlag(afterNbt, afterData, "stabilizersValid", "stabilizers_valid");
            Boolean active = firstStrictFlag(afterNbt, afterData, "active", "Active");
            if (active == null && props.has("active")) {
                active = asStrictTruthyFlag(props.get("active"));
            }
            details.addProperty("draconic.coreValid", String.valueOf(coreValid));
            details.addProperty("draconic.stabilizersValid", String.valueOf(stabValid));
            details.addProperty("draconic.active", String.valueOf(active));
            boolean formed = (Boolean.TRUE.equals(coreValid) && Boolean.TRUE.equals(stabValid))
                    || Boolean.TRUE.equals(active);
            if (formed) {
                return proofResult(true, "multiblock", dir, path, expected, null, 1.0, null,
                        "nbt", "Draconic Energy Core formed (coreValid=" + coreValid
                                + ", stabilizersValid=" + stabValid + ", active=" + active + ")", details);
            }
            if (coreValid != null || stabValid != null || active != null) {
                return proofResult(false, "multiblock", dir, path, expected, null, 0.0, null,
                        "nbt", "Draconic Energy Core not formed (coreValid=" + coreValid
                                + ", stabilizersValid=" + stabValid + ", active=" + active + ")", details);
            }
        }

        // Check explicit boolean/numeric flags (fail if ANY explicit flag is false before accepting true).
        String firstTrueFlag = null;
        for (String key : MULTIBLOCK_BOOL_KEYS) {
            JsonElement el = afterNbt.has(key) ? afterNbt.get(key) : afterData.get(key);
            if (el != null && !el.isJsonNull()) {
                Boolean val = asStrictTruthyFlag(el);
                details.addProperty("flag." + key, el.toString());
                if (Boolean.FALSE.equals(val)) {
                    return proofResult(false, "multiblock", dir, path, expected, null, 0.0, null,
                            "nbt", "Multiblock flag '" + key + "' is explicitly false", details);
                }
                if (Boolean.TRUE.equals(val) && firstTrueFlag == null) {
                    firstTrueFlag = key;
                }
            }
        }
        if (firstTrueFlag != null) {
            return proofResult(true, "multiblock", dir, path, expected, null, 1.0, null,
                    "nbt", "Multiblock flag '" + firstTrueFlag + "' is true/formed", details);
        }

        // Check compound multiblock structures (ie_mb, multiblockData, Tinkers multiblock / structure)
        for (String key : MULTIBLOCK_OBJ_KEYS) {
            JsonElement el = afterNbt.has(key) ? afterNbt.get(key) : afterData.get(key);
            if (el != null && !el.isJsonNull()) {
                // Do not treat a provider metadata wrapper lacking 'assembled' as a formed Tinkers NBT compound.
                if ("multiblock".equals(key) && el.isJsonObject()
                        && el.getAsJsonObject().has("provider") && !el.getAsJsonObject().has("assembled")) {
                    continue;
                }
                // Strict IE zero-fake-pass: reject dummy slave parts (multiblockslave=true or *_dummy BE id).
                if ("ie_mb".equals(key) && isIeDummyPart(afterNbt, props)) {
                    details.addProperty("ieDummyRejected", true);
                    details.addProperty("beId", JsonUtil.getString(afterNbt, "id", ""));
                    if (props.has("multiblockslave")) {
                        details.addProperty("property.multiblockslave", normLower(asString(props.get("multiblockslave"))));
                    }
                    return proofResult(false, "multiblock", dir, path, expected, null, 0.0, null,
                            "nbt", "IE multiblock part is a dummy (multiblockslave=true or *_dummy); master required", details);
                }
                Boolean valid = evaluateMultiblockElement(el, "structure".equals(key));
                details.addProperty("obj." + key, el.isJsonObject() ? "object(" + el.getAsJsonObject().size() + ")" : el.toString());
                if (Boolean.TRUE.equals(valid)) {
                    return proofResult(true, "multiblock", dir, path, expected, null, 1.0, null,
                            "nbt", "Multiblock key '" + key + "' is present and formed", details);
                }
                if (Boolean.FALSE.equals(valid)) {
                    return proofResult(false, "multiblock", dir, path, expected, null, 0.0, null,
                            "nbt", "Multiblock key '" + key + "' is empty or explicitly unformed", details);
                }
            }
        }

        // BigReactors / ExtremeReactors ZeroCore v26.4: zcvase_payload.multiblockData
        JsonElement zcMb = querySimplePath(afterNbt, PATH_ZCVASE_MULTIBLOCK);
        if (zcMb != null && zcMb.isJsonObject()) {
            JsonObject mbObj = zcMb.getAsJsonObject();
            details.addProperty("obj.zcvase_payload.multiblockData", "object(" + mbObj.size() + ")");
            Boolean valid = evaluateZeroCoreMultiblock(mbObj);
            if (Boolean.TRUE.equals(valid)) {
                return proofResult(true, "multiblock", dir, path, expected, null, 1.0, null,
                        "nbt", "ZeroCore multiblockData at 'zcvase_payload.multiblockData' is formed", details);
            }
            if (Boolean.FALSE.equals(valid)) {
                return proofResult(false, "multiblock", dir, path, expected, null, 0.0, null,
                        "nbt", "ZeroCore multiblockData is empty or explicitly unformed", details);
            }
        }

        // Bounded check for nested formed/assembled flags (e.g. multiblock.formed)
        Boolean nestedFlag = findNestedMultiblockFlag(afterNbt, 3);
        if (Boolean.TRUE.equals(nestedFlag)) {
            return proofResult(true, "multiblock", dir, path, expected, null, 1.0, null,
                    "nbt", "Nested multiblock formed/assembled flag is true", details);
        }

        return proofResult(false, "multiblock", dir, path, expected, null, 0.0, null,
                "nbt", "No formed/assembled multiblock flag found", details);
    }

    private static Boolean evaluateZeroCoreMultiblock(JsonObject mbObj) {
        if (mbObj == null || mbObj.isEmpty()) return false;
        for (String k : MULTIBLOCK_BOOL_KEYS) {
            if (mbObj.has(k)) {
                Boolean f = asStrictTruthyFlag(mbObj.get(k));
                if (Boolean.FALSE.equals(f)) return false;
                if (Boolean.TRUE.equals(f)) return true;
            }
        }
        if (mbObj.has("valid") && Boolean.FALSE.equals(asStrictTruthyFlag(mbObj.get("valid")))) {
            return false;
        }
        if (mbObj.has("active") && Boolean.TRUE.equals(asStrictTruthyFlag(mbObj.get("active")))) {
            return true;
        }
        if (mbObj.has("Active") && Boolean.TRUE.equals(asStrictTruthyFlag(mbObj.get("Active")))) {
            return true;
        }
        JsonObject internal = getObject(mbObj, "internaldata");
        if (internal != null && !internal.isEmpty()) {
            return true;
        }
        return false;
    }

    private static boolean isIeDummyPart(JsonObject nbt, JsonObject props) {
        if (props != null && props.has("multiblockslave")) {
            String sv = normLower(asString(props.get("multiblockslave")));
            if ("true".equals(sv) || "1".equals(sv) || "1b".equals(sv)) {
                return true;
            }
        }
        if (nbt != null && nbt.has("id")) {
            String beId = JsonUtil.getString(nbt, "id", "");
            if (endsWithIgnoreCaseAscii(beId, "_dummy")) {
                return true;
            }
        }
        return false;
    }

    private static Boolean firstStrictFlag(JsonObject nbt, JsonObject root, String... keys) {
        for (String k : keys) {
            JsonElement el = nbt.has(k) ? nbt.get(k) : root.get(k);
            if (el != null && !el.isJsonNull()) {
                Boolean b = asStrictTruthyFlag(el);
                if (b != null) return b;
            }
        }
        return null;
    }

    private static Boolean evaluateMultiblockElement(JsonElement el) {
        return evaluateMultiblockElement(el, false);
    }

    private static Boolean evaluateMultiblockElement(JsonElement el, boolean requireBoundsForObject) {
        if (el == null || el.isJsonNull()) return null;
        if (el.isJsonObject()) {
            JsonObject obj = el.getAsJsonObject();
            if (obj.isEmpty()) return false;
            for (String k : MULTIBLOCK_BOOL_KEYS) {
                if (obj.has(k)) {
                    Boolean f = asStrictTruthyFlag(obj.get(k));
                    if (Boolean.FALSE.equals(f)) return false;
                }
            }
            if (obj.has("valid")) {
                Boolean f = asStrictTruthyFlag(obj.get("valid"));
                if (Boolean.FALSE.equals(f)) return false;
            }
            if (requireBoundsForObject) {
                boolean hasBounds = obj.has("min") || obj.has("max") || obj.has("minPos") || obj.has("maxPos")
                        || obj.has("width") || obj.has("height") || obj.has("length") || obj.has("size");
                return hasBounds;
            }
            return true;
        }
        return asStrictTruthyFlag(el);
    }

    private static Boolean findNestedMultiblockFlag(JsonObject obj, int maxDepth) {
        if (obj == null || maxDepth <= 0) return null;
        for (Map.Entry<String, JsonElement> e : obj.entrySet()) {
            String k = e.getKey();
            JsonElement v = e.getValue();
            if (v == null || !v.isJsonObject()) continue;
            JsonObject child = v.getAsJsonObject();
            for (String flagKey : MULTIBLOCK_BOOL_KEYS) {
                if (child.has(flagKey)) {
                    Boolean f = asStrictTruthyFlag(child.get(flagKey));
                    if (Boolean.TRUE.equals(f)) return true;
                }
            }
            if (containsIgnoreCaseAscii(k, "multiblock") || containsIgnoreCaseAscii(k, "controller")) {
                Boolean deep = findNestedMultiblockFlag(child, maxDepth - 1);
                if (Boolean.TRUE.equals(deep)) return true;
            }
        }
        return null;
    }

    private static JsonObject evalMeOnline(
            JsonObject beforeData, JsonObject afterData, String path, String expected, String dir, String bsCheck) {
        JsonObject details = new JsonObject();
        JsonObject afterNbt = extractNbtView(afterData);
        JsonObject props = extractProperties(afterData);

        if (!bsCheck.isEmpty()) {
            BlockStateMatch bs = checkBlockState(afterData, bsCheck);
            details.addProperty("blockstateCheck", bsCheck);
            details.addProperty("blockstateMatched", bs.matched);
            details.addProperty("blockstateReason", bs.reason);
            if (!bs.matched) {
                return proofResult(false, "me_online", dir, path, expected, null, 0.0, null,
                        "blockstate", "blockstate_check failed: " + bs.reason, details);
            }
        }

        // Check blockstate "state" property (AE2 controller: online / has_channel vs offline / conflict)
        boolean onlineByState = false;
        if (props.has("state")) {
            String st = normLower(asString(props.get("state")));
            details.addProperty("blockState", st);
            if ("offline".equals(st) || "conflict".equals(st) || "missing_channel".equals(st)) {
                return proofResult(false, "me_online", dir, path, expected, null, 0.0, null,
                        "blockstate", "ME block state is '" + st + "'", details);
            }
            if ("online".equals(st) || "has_channel".equals(st)) {
                onlineByState = true;
            }
        }

        if (!path.isEmpty()) {
            JsonElement el = queryEither(afterNbt, afterData, path);
            Double num = asFiniteDouble(el);
            Boolean flag = asStrictTruthyFlag(el);
            boolean pass = (num != null && num > 0.0) || Boolean.TRUE.equals(flag);
            return proofResult(pass, "me_online", dir, path, expected, null, num != null ? num : (pass ? 1.0 : 0.0),
                    null, "nbt", pass ? "ME path '" + path + "' active" : "ME path '" + path + "' inactive/zero", details);
        }

        // Inspect nested "ae2" object if present
        JsonObject ae2Obj = getObject(afterNbt, "ae2");
        if (ae2Obj == null) ae2Obj = getObject(afterData, "ae2");
        if (ae2Obj != null) {
            for (String fk : ME_FLAG_KEYS) {
                if (ae2Obj.has(fk)) {
                    Boolean f = asStrictTruthyFlag(ae2Obj.get(fk));
                    details.addProperty("ae2." + fk, ae2Obj.get(fk).toString());
                    if (Boolean.FALSE.equals(f)) {
                        return proofResult(false, "me_online", dir, path, expected, null, 0.0, null,
                                "nbt", "ae2." + fk + " is explicitly false", details);
                    }
                    if (Boolean.TRUE.equals(f)) {
                        return proofResult(true, "me_online", dir, path, expected, null, 1.0, null,
                                "nbt", "ae2." + fk + " is true", details);
                    }
                }
            }
            for (String nk : ME_NUMERIC_KEYS) {
                Double v = asFiniteDouble(ae2Obj.get(nk));
                if (v != null && v > 0.0) {
                    details.addProperty("ae2." + nk, v);
                    return proofResult(true, "me_online", dir, path, expected, null, v, null,
                            "nbt", "ae2." + nk + "=" + v + " > 0", details);
                }
            }
        }

        // Explicit flags at root/NBT
        for (String fk : ME_FLAG_KEYS) {
            JsonElement el = afterNbt.has(fk) ? afterNbt.get(fk) : afterData.get(fk);
            if (el != null && !el.isJsonNull()) {
                Boolean f = asStrictTruthyFlag(el);
                details.addProperty("flag." + fk, el.toString());
                if (Boolean.FALSE.equals(f)) {
                    return proofResult(false, "me_online", dir, path, expected, null, 0.0, null,
                            "nbt", "ME flag '" + fk + "' is explicitly false", details);
                }
                if (Boolean.TRUE.equals(f)) {
                    return proofResult(true, "me_online", dir, path, expected, null, 1.0, null,
                            "nbt", "ME flag '" + fk + "' is true", details);
                }
            }
        }

        // Numeric power/channels in NBT or capabilities
        for (String nk : ME_NUMERIC_KEYS) {
            Double v = asFiniteDouble(afterNbt.get(nk));
            if (v == null) v = asFiniteDouble(afterData.get(nk));
            if (v != null && v > 0.0) {
                details.addProperty("powerKey", nk);
                details.addProperty("value", v);
                return proofResult(true, "me_online", dir, path, expected, null, v, null,
                        "nbt", "ME " + nk + "=" + v + " > 0", details);
            }
        }

        Double capEnergy = extractCapabilityEnergy(afterData);
        if (capEnergy != null && capEnergy > 0.0) {
            details.addProperty("capabilityEnergy", capEnergy);
            return proofResult(true, "me_online", dir, path, expected, null, capEnergy, null,
                    "capabilities", "ME energy capability=" + capEnergy + " > 0", details);
        }

        if (onlineByState) {
            return proofResult(true, "me_online", dir, path, expected, null, 1.0, null,
                    "blockstate", "AE2 block state is online/has_channel", details);
        }

        return proofResult(false, "me_online", dir, path, expected, null, 0.0, null,
                "nbt", "No online state, active channel, or non-zero power found", details);
    }

    private static JsonObject evalItemDelta(
            JsonObject beforeData, JsonObject afterData, String path, String expected, String dir) {
        JsonObject details = new JsonObject();
        boolean drain = "drain".equals(dir);

        // Build candidate matched-source comparisons (NEVER sum NBT + Capabilities together,
        // NEVER compare an NBT reading from BEFORE against a Capability reading from AFTER,
        // and NEVER compare one capability face against a different face!).
        ItemInventory beforeNbtInv = extractNbtItems(beforeData, path);
        ItemInventory afterNbtInv = extractNbtItems(afterData, path);
        if (beforeNbtInv == null && afterNbtInv != null && isAuthoritativeEmptyNbtContainer(beforeData, afterData)) {
            beforeNbtInv = ItemInventory.EMPTY;
        } else if (afterNbtInv == null && beforeNbtInv != null && isAuthoritativeEmptyNbtContainer(afterData, beforeData)) {
            afterNbtInv = ItemInventory.EMPTY;
        }

        List<ItemComparison> attempts = new ArrayList<>();
        if (beforeNbtInv != null || afterNbtInv != null) {
            attempts.add(new ItemComparison("nbt",
                    beforeNbtInv != null ? beforeNbtInv : ItemInventory.EMPTY,
                    afterNbtInv != null ? afterNbtInv : ItemInventory.EMPTY,
                    beforeNbtInv != null && afterNbtInv != null,
                    afterNbtInv != null));
        }

        ItemInventory beforeCapInv = extractCapabilityItems(beforeData);
        ItemInventory afterCapInv = extractCapabilityItems(afterData);
        if (beforeCapInv != null || afterCapInv != null) {
            attempts.add(new ItemComparison("capabilities",
                    beforeCapInv != null ? beforeCapInv : ItemInventory.EMPTY,
                    afterCapInv != null ? afterCapInv : ItemInventory.EMPTY,
                    beforeCapInv != null && afterCapInv != null,
                    afterCapInv != null));
        }
        appendMatchingItemSideComparisons(beforeData, afterData, attempts);

        // If nbtPath is a scalar numeric progress counter (e.g. Avaritia Neutron Collector progress)
        if (!path.isEmpty()) {
            Double bScalar = beforeData != null ? asFiniteDouble(queryEither(extractNbtView(beforeData), beforeData, path)) : null;
            Double aScalar = asFiniteDouble(queryEither(extractNbtView(afterData), afterData, path));
            if (aScalar != null) {
                double bv = bScalar != null ? bScalar : 0.0;
                double delta = aScalar - bv;
                boolean pass = drain ? (bScalar != null && aScalar < bv) : (aScalar > bv);
                details.addProperty("scalarPath", path);
                return proofResult(pass, "item_delta", dir, path, expected, bv, aScalar, delta,
                        "nbt", String.format(Locale.ROOT, "Scalar '%s': %.2f -> %.2f (delta=%+.2f)", path, bv, aScalar, delta),
                        details);
            }
        }

        if (attempts.isEmpty()) {
            JsonObject collectorVerdict = evalNeutronCollectorProgress(beforeData, afterData, path, expected, dir, details);
            if (collectorVerdict != null) {
                return collectorVerdict;
            }
            return proofResult(false, "item_delta", dir, path, expected, null, null, null,
                    "none", "No item inventory or item capability found in snapshots", details);
        }

        ItemComparison bestFail = null;
        boolean anyBeforeSource = beforeNbtInv != null || beforeCapInv != null;
        for (ItemComparison cmp : attempts) {
            // For drain: require BOTH snapshots to actually report that source so missing after never fakes a drain.
            if (drain && !cmp.bothPresent) {
                if (bestFail == null) bestFail = cmp;
                continue;
            }
            if (!drain && !cmp.bothPresent && anyBeforeSource) {
                if (bestFail == null) bestFail = cmp;
                continue;
            }
            if (!cmp.afterPresent) {
                if (bestFail == null) bestFail = cmp;
                continue;
            }

            if (!expected.isEmpty()) {
                long bExp = cmp.before.countMatching(expected);
                long aExp = cmp.after.countMatching(expected);
                long delta = aExp - bExp;
                boolean pass = drain ? (aExp < bExp) : (aExp > bExp);
                if (pass) {
                    details.addProperty("expectedItem", expected);
                    details.addProperty("matchedBefore", bExp);
                    details.addProperty("matchedAfter", aExp);
                    return proofResult(true, "item_delta", dir, path, expected,
                            (double) bExp, (double) aExp, (double) delta, cmp.source,
                            String.format(Locale.ROOT, "Item '%s' %s: %d -> %d (delta=%+d)",
                                    expected, cmp.source, bExp, aExp, delta), details);
                }
                if (bestFail == null) bestFail = cmp;
                continue;
            }

            long bTot = cmp.before.total;
            long aTot = cmp.after.total;
            long totDelta = aTot - bTot;
            List<String> increased = cmp.after.increasedFrom(cmp.before);

            boolean pass = drain ? (aTot < bTot) : (aTot > bTot || !increased.isEmpty());
            if (pass) {
                details.addProperty("beforeTotal", bTot);
                details.addProperty("afterTotal", aTot);
                if (!increased.isEmpty()) {
                    JsonArray incArr = new JsonArray();
                    for (String s : increased) incArr.add(s);
                    details.add("increasedItems", incArr);
                }
                String reason = drain
                        ? String.format(Locale.ROOT, "Items drained (%s): %d -> %d (delta=%+d)", cmp.source, bTot, aTot, totDelta)
                        : (!increased.isEmpty() && totDelta <= 0
                                ? String.format(Locale.ROOT, "Produced item delta (%s): %s (total %d -> %d)", cmp.source, increased, bTot, aTot)
                                : String.format(Locale.ROOT, "Items increased (%s): %d -> %d (delta=%+d)", cmp.source, bTot, aTot, totDelta));
                return proofResult(true, "item_delta", dir, path, expected,
                        (double) bTot, (double) aTot, (double) totDelta, cmp.source, reason, details);
            }
            if (bestFail == null) bestFail = cmp;
        }

        // Strict Avaritia Neutron Collector progress fallback when manifest leaves nbt_path=""
        if (path.isEmpty() && expected.isEmpty()) {
            JsonObject collectorVerdict = evalNeutronCollectorProgress(beforeData, afterData, path, expected, dir, details);
            if (collectorVerdict != null && JsonUtil.getBool(collectorVerdict, "passed", false)) {
                return collectorVerdict;
            }
        }

        // Strict fail reporting using primary attempted source
        ItemComparison f = bestFail != null ? bestFail : attempts.get(0);
        if (!expected.isEmpty()) {
            long bExp = f.before.countMatching(expected);
            long aExp = f.after.countMatching(expected);
            return proofResult(false, "item_delta", dir, path, expected,
                    (double) bExp, (double) aExp, (double) (aExp - bExp), f.source,
                    String.format(Locale.ROOT, "No %s delta for item '%s' (%d -> %d)",
                            dir, expected, bExp, aExp), details);
        }
        long bTot = f.before.total;
        long aTot = f.after.total;
        return proofResult(false, "item_delta", dir, path, expected,
                (double) bTot, (double) aTot, (double) (aTot - bTot), f.source,
                String.format(Locale.ROOT, "No strict %s item delta (%s: %d -> %d)",
                        dir, f.source, bTot, aTot), details);
    }

    private static JsonObject evalEnergyDelta(
            JsonObject beforeData, JsonObject afterData, String path, String expected, String dir,
            double allowEquilibratedMin) {
        JsonObject details = new JsonObject();
        boolean drain = "drain".equals(dir);

        // Matched source comparisons: Transfer API EnergyHandler vs same-side EnergyHandler vs NBT keys (NEVER mix!).
        List<NamedDoublePair> pairs = new ArrayList<>();
        Double bCap = null;
        if (path.isEmpty()) {
            bCap = beforeData != null ? extractCapabilityEnergy(beforeData) : null;
            Double aCap = extractCapabilityEnergy(afterData);
            if (bCap != null || aCap != null) {
                pairs.add(new NamedDoublePair("capabilities", "capabilities.energy", bCap, aCap));
            }
            appendMatchingEnergySidePairs(beforeData, afterData, pairs);
        }

        Map<String, Double> bNbtMap = beforeData != null ? extractNbtEnergyReadings(beforeData, path) : Collections.emptyMap();
        Map<String, Double> aNbtMap = extractNbtEnergyReadings(afterData, path);
        if (!aNbtMap.isEmpty() || !bNbtMap.isEmpty()) {
            if (bNbtMap.isEmpty()) {
                for (Map.Entry<String, Double> e : aNbtMap.entrySet()) {
                    pairs.add(new NamedDoublePair("nbt", e.getKey(), null, e.getValue()));
                }
            } else if (aNbtMap.isEmpty()) {
                for (Map.Entry<String, Double> e : bNbtMap.entrySet()) {
                    pairs.add(new NamedDoublePair("nbt", e.getKey(), e.getValue(), null));
                }
            } else {
                for (Map.Entry<String, Double> e : aNbtMap.entrySet()) {
                    String k = e.getKey();
                    pairs.add(new NamedDoublePair("nbt", k, bNbtMap.get(k), e.getValue()));
                }
                for (Map.Entry<String, Double> e : bNbtMap.entrySet()) {
                    String k = e.getKey();
                    if (!aNbtMap.containsKey(k)) {
                        pairs.add(new NamedDoublePair("nbt", k, e.getValue(), null));
                    }
                }
            }
        }

        if (pairs.isEmpty()) {
            return proofResult(false, "energy_delta", dir, path, expected, null, null, null,
                    "none", "No energy capability or Energy/FE/RF/stored NBT key found", details);
        }

        NamedDoublePair primary = null;
        boolean anyBeforeEnergy = (bCap != null) || !bNbtMap.isEmpty();
        for (NamedDoublePair p : pairs) {
            if (p.after == null || !Double.isFinite(p.after)) continue;
            if (drain && (p.before == null || !Double.isFinite(p.before))) continue;
            // Never assume missing before=0 when before already reported a different energy key or source.
            if (!drain && p.before == null && anyBeforeEnergy) continue;
            double bv = (p.before != null && Double.isFinite(p.before)) ? p.before : 0.0;

            double av = p.after;
            double delta = av - bv;
            boolean pass = drain ? (av < bv) : (av > bv);
            if (pass) {
                details.addProperty("key", p.key);
                return proofResult(true, "energy_delta", dir, path, expected, bv, av, delta, p.source,
                        String.format(Locale.ROOT, "Energy %s (%s): %.0f -> %.0f (delta=%+.0f)",
                                drain ? "drained" : "increased", p.key, bv, av, delta), details);
            }
            if (primary == null) {
                primary = p;
            }
        }
        if (primary == null) {
            primary = pairs.get(0);
        }

        // Opt-in equilibrated check ONLY when explicitly requested (> 0) and NOT draining
        if (!drain && allowEquilibratedMin > 0.0) {
            for (NamedDoublePair p : pairs) {
                if (p.after != null && Double.isFinite(p.after) && p.after >= allowEquilibratedMin) {
                    double bv = (p.before != null && Double.isFinite(p.before)) ? p.before : p.after;
                    details.addProperty("key", p.key);
                    details.addProperty("equilibrated", true);
                    details.addProperty("allowEquilibratedMin", allowEquilibratedMin);
                    return proofResult(true, "energy_delta", dir, path, expected, bv, p.after, p.after - bv,
                            p.source, String.format(Locale.ROOT,
                                    "Equilibrated energy (%s): %.0f >= min %.0f (delta=%+.0f)",
                                    p.key, p.after, allowEquilibratedMin, p.after - bv), details);
                }
            }
        }

        Double bv = primary.before;
        Double av = primary.after;
        Double delta = (bv != null && av != null) ? (av - bv) : null;
        details.addProperty("key", primary.key);
        return proofResult(false, "energy_delta", dir, path, expected, bv, av, delta, primary.source,
                String.format(Locale.ROOT, "No strict %s energy delta (%s: %s -> %s)",
                        dir, primary.key, fmtNum(bv), fmtNum(av)), details);
    }

    private static JsonObject evalFluidDelta(
            JsonObject beforeData, JsonObject afterData, String path, String expected, String dir) {
        JsonObject details = new JsonObject();
        boolean drain = "drain".equals(dir);

        FluidInventory bNbt = extractNbtFluids(beforeData, path);
        FluidInventory aNbt = extractNbtFluids(afterData, path);
        if (bNbt == null && aNbt != null && isAuthoritativeEmptyNbtContainer(beforeData, afterData)) {
            bNbt = FluidInventory.EMPTY;
        } else if (aNbt == null && bNbt != null && isAuthoritativeEmptyNbtContainer(afterData, beforeData)) {
            aNbt = FluidInventory.EMPTY;
        }
        FluidInventory bCap = path.isEmpty() ? extractCapabilityFluids(beforeData) : null;
        FluidInventory aCap = path.isEmpty() ? extractCapabilityFluids(afterData) : null;

        List<FluidComparison> attempts = new ArrayList<>();
        if (bCap != null || aCap != null) {
            attempts.add(new FluidComparison("capabilities",
                    bCap != null ? bCap : FluidInventory.EMPTY,
                    aCap != null ? aCap : FluidInventory.EMPTY,
                    bCap != null && aCap != null,
                    aCap != null));
        }
        if (path.isEmpty()) {
            appendMatchingFluidSideComparisons(beforeData, afterData, attempts);
        }
        if (bNbt != null || aNbt != null) {
            attempts.add(new FluidComparison("nbt",
                    bNbt != null ? bNbt : FluidInventory.EMPTY,
                    aNbt != null ? aNbt : FluidInventory.EMPTY,
                    bNbt != null && aNbt != null,
                    aNbt != null));
        }

        if (attempts.isEmpty()) {
            return proofResult(false, "fluid_delta", dir, path, expected, null, null, null,
                    "none", "No fluid tank NBT or FluidHandler capability found", details);
        }

        FluidComparison bestFail = null;
        boolean anyBeforeFluid = bCap != null || bNbt != null;
        for (FluidComparison cmp : attempts) {
            if (drain && !cmp.bothPresent) {
                if (bestFail == null) bestFail = cmp;
                continue;
            }
            if (!drain && !cmp.bothPresent && anyBeforeFluid) {
                if (bestFail == null) bestFail = cmp;
                continue;
            }
            if (!cmp.afterPresent) {
                if (bestFail == null) bestFail = cmp;
                continue;
            }
            if (!expected.isEmpty()) {
                long bVal = cmp.before.amountMatching(expected);
                long aVal = cmp.after.amountMatching(expected);
                long delta = aVal - bVal;
                boolean pass = drain ? (aVal < bVal) : (aVal > bVal);
                if (pass) {
                    details.addProperty("expectedFluid", expected);
                    return proofResult(true, "fluid_delta", dir, path, expected,
                            (double) bVal, (double) aVal, (double) delta, cmp.source,
                            String.format(Locale.ROOT, "Fluid '%s' (%s): %d -> %d mB (delta=%+d)",
                                    expected, cmp.source, bVal, aVal, delta), details);
                }
                if (bestFail == null) bestFail = cmp;
                continue;
            }
            long bTot = cmp.before.totalMb;
            long aTot = cmp.after.totalMb;
            long delta = aTot - bTot;
            List<String> inc = cmp.after.increasedFrom(cmp.before);
            boolean pass = drain ? (aTot < bTot) : (aTot > bTot || !inc.isEmpty());
            if (pass) {
                if (!inc.isEmpty()) {
                    JsonArray arr = new JsonArray();
                    for (String s : inc) arr.add(s);
                    details.add("increasedFluids", arr);
                }
                return proofResult(true, "fluid_delta", dir, path, expected,
                        (double) bTot, (double) aTot, (double) delta, cmp.source,
                        String.format(Locale.ROOT, "Fluid %s (%s): %d -> %d mB (delta=%+d)",
                                drain ? "drained" : "increased", cmp.source, bTot, aTot, delta), details);
            }
            if (bestFail == null) bestFail = cmp;
        }

        FluidComparison f = bestFail != null ? bestFail : attempts.get(0);
        return proofResult(false, "fluid_delta", dir, path, expected,
                (double) f.before.totalMb, (double) f.after.totalMb, (double) (f.after.totalMb - f.before.totalMb),
                f.source, String.format(Locale.ROOT, "No strict %s fluid delta (%s: %d -> %d mB)",
                        dir, f.source, f.before.totalMb, f.after.totalMb), details);
    }

    private static JsonObject evalPressure(
            JsonObject beforeData, JsonObject afterData, String path, String expected, String dir,
            double allowEquilibratedMin) {
        JsonObject details = new JsonObject();
        boolean drain = "drain".equals(dir);

        Map<String, Double> bMap = beforeData != null ? extractPressureReadings(beforeData, path) : Collections.emptyMap();
        Map<String, Double> aMap = extractPressureReadings(afterData, path);
        if (aMap.isEmpty()) {
            return proofResult(false, "pressure", dir, path, expected, null, null, null,
                    "nbt", "No PneumaticCraft air/pressure key found in afterData", details);
        }

        String primaryKey = null;
        for (String key : aMap.keySet()) {
            if (primaryKey == null) primaryKey = key;
            Double av = aMap.get(key);
            if (av == null || !Double.isFinite(av)) continue;
            Double bvObj = bMap.get(key);
            if (bvObj == null && !bMap.isEmpty()) continue;
            if (drain && bvObj == null) continue;
            double bv = bvObj != null && Double.isFinite(bvObj) ? bvObj : 0.0;
            double delta = av - bv;
            boolean pass = drain ? (av < bv) : (av > 0.0 && av > bv);
            if (pass) {
                details.addProperty("key", key);
                return proofResult(true, "pressure", dir, path, expected, bv, av, delta, "nbt",
                        String.format(Locale.ROOT, "Pressure '%s': %.3f -> %.3f (delta=%+.3f)", key, bv, av, delta),
                        details);
            }
            primaryKey = key;
        }

        if (!drain && allowEquilibratedMin > 0.0) {
            for (Map.Entry<String, Double> e : aMap.entrySet()) {
                double av = e.getValue();
                if (Double.isFinite(av) && av > 0.0 && av >= allowEquilibratedMin) {
                    Double bvObj = bMap.get(e.getKey());
                    double bv = bvObj != null && Double.isFinite(bvObj) ? bvObj : av;
                    details.addProperty("key", e.getKey());
                    details.addProperty("equilibrated", true);
                    details.addProperty("allowEquilibratedMin", allowEquilibratedMin);
                    return proofResult(true, "pressure", dir, path, expected, bv, av, av - bv, "nbt",
                            String.format(Locale.ROOT, "Equilibrated pressure '%s': %.3f >= min %.3f",
                                    e.getKey(), av, allowEquilibratedMin), details);
                }
            }
        }

        String pk = primaryKey != null ? primaryKey : "air";
        Double bv = bMap.get(pk);
        Double av = aMap.get(pk);
        Double delta = (bv != null && av != null) ? (av - bv) : null;
        details.addProperty("key", pk);
        return proofResult(false, "pressure", dir, path, expected, bv, av, delta, "nbt",
                String.format(Locale.ROOT, "No strict %s pressure (require after>0 && after>before; %s: %s -> %s)",
                        dir, pk, fmtNum(bv), fmtNum(av)), details);
    }

    private static JsonObject evalBlockExists(
            JsonObject afterData, String path, String expected, String dir, String bsCheck) {
        JsonObject details = new JsonObject();
        if (afterData.has("loaded") && !JsonUtil.getBool(afterData, "loaded", true)) {
            details.addProperty("loaded", false);
            return proofResult(false, "block_exists", dir, path, expected, null, 0.0, null,
                    "blockstate", "Chunk at target position is not loaded", details);
        }
        String blockId = extractBlockId(afterData);
        details.addProperty("blockId", blockId);

        if (AIR_IDS.contains(normLower(blockId))) {
            return proofResult(false, "block_exists", dir, path, expected, null, 0.0, null,
                    "blockstate", "Block is air or missing (got '" + blockId + "')", details);
        }

        if (!expected.isEmpty() && !matchesResourceId(blockId, expected)) {
            return proofResult(false, "block_exists", dir, path, expected, null, 0.0, null,
                    "blockstate", "Block ID '" + blockId + "' does not match expected '" + expected + "'", details);
        }

        if (!bsCheck.isEmpty()) {
            BlockStateMatch bs = checkBlockState(afterData, bsCheck);
            details.addProperty("blockstateCheck", bsCheck);
            details.addProperty("blockstateMatched", bs.matched);
            if (!bs.matched) {
                return proofResult(false, "block_exists", dir, path, expected, null, 0.0, null,
                        "blockstate", "blockstate_check failed: " + bs.reason, details);
            }
        }

        return proofResult(true, "block_exists", dir, path, expected, null, 1.0, null,
                "blockstate", "Block exists: " + blockId, details);
    }

    // -------------------------------------------------------------------------
    // Snapshot extraction helpers (pure Java)
    // -------------------------------------------------------------------------

    private static JsonObject extractNbtView(JsonObject snap) {
        if (snap == null) return EMPTY_JSON;
        JsonObject nbt = getObject(snap, "nbt");
        return nbt != null ? nbt : snap;
    }

    private static String extractBlockId(JsonObject snap) {
        if (snap == null) return "";
        String id = JsonUtil.getString(snap, "blockId", "");
        if (!id.isEmpty()) return id;
        JsonObject block = getObject(snap, "block");
        if (block != null) {
            id = JsonUtil.getString(block, "id", "");
            if (!id.isEmpty()) return id;
            id = JsonUtil.getString(block, "blockId", "");
            if (!id.isEmpty()) return id;
        }
        JsonObject bs = getObject(snap, "blockState");
        if (bs != null) {
            id = JsonUtil.getString(bs, "id", "");
            if (!id.isEmpty()) return id;
        }
        id = JsonUtil.getString(snap, "blockStateString", "");
        if (!id.isEmpty()) {
            int br = id.indexOf('[');
            return br >= 0 ? id.substring(0, br) : id;
        }
        return JsonUtil.getString(snap, "id", "");
    }

    private static JsonObject extractProperties(JsonObject snap) {
        if (snap == null) return EMPTY_JSON;
        JsonObject props = getObject(snap, "properties");
        if (props != null) return props;
        JsonObject block = getObject(snap, "block");
        if (block != null) {
            props = getObject(block, "properties");
            if (props != null) return props;
        }
        JsonObject bs = getObject(snap, "blockState");
        if (bs != null) {
            props = getObject(bs, "properties");
            if (props != null) return props;
        }
        String stateStr = JsonUtil.getString(snap, "blockStateString", "");
        if (stateStr.isEmpty()) stateStr = JsonUtil.getString(snap, "stateString", "");
        return parseBracketProperties(stateStr);
    }

    private static JsonObject parseBracketProperties(String stateStr) {
        if (stateStr == null) return EMPTY_JSON;
        int l = stateStr.indexOf('[');
        int r = stateStr.lastIndexOf(']');
        if (l < 0 || r <= l + 1) return EMPTY_JSON;
        JsonObject out = new JsonObject();
        int i = l + 1;
        while (i < r) {
            int comma = stateStr.indexOf(',', i);
            int end = (comma < 0 || comma > r) ? r : comma;
            int eq = stateStr.indexOf('=', i);
            if (eq > i && eq < end - 1) {
                String k = trimmedSlice(stateStr, i, eq);
                String v = trimmedSlice(stateStr, eq + 1, end);
                if (!k.isEmpty() && !v.isEmpty()) {
                    out.addProperty(k, v);
                }
            }
            i = end + 1;
        }
        return out;
    }

    private static BlockStateMatch checkBlockState(JsonObject snap, String spec) {
        int l = spec.indexOf('[');
        String expectedId = (l >= 0 ? spec.substring(0, l) : spec).trim();
        JsonObject expectedProps = parseBracketProperties(spec);
        String actualId = extractBlockId(snap);
        JsonObject actualProps = extractProperties(snap);

        if (AIR_IDS.contains(normLower(actualId))) {
            return new BlockStateMatch(false, "actual block is air or missing");
        }
        if (!expectedId.isEmpty() && !matchesResourceId(actualId, expectedId)) {
            return new BlockStateMatch(false, "expected id '" + expectedId + "', got '" + actualId + "'");
        }
        for (Map.Entry<String, JsonElement> e : expectedProps.entrySet()) {
            String k = e.getKey();
            String expVal = normLower(asString(e.getValue()));
            if (!actualProps.has(k)) {
                return new BlockStateMatch(false, "missing property '" + k + "'");
            }
            String actVal = normLower(asString(actualProps.get(k)));
            if (!expVal.equals(actVal)) {
                return new BlockStateMatch(false, "property '" + k + "' expected '" + expVal + "', got '" + actVal + "'");
            }
        }
        return new BlockStateMatch(true, "matched");
    }

    private static Double extractCapabilityEnergy(JsonObject snap) {
        if (snap == null) return null;
        JsonObject caps = getObject(snap, "capabilities");
        if (caps == null) caps = getObject(snap, "caps");
        if (caps == null) return null;

        JsonElement energyEl = caps.get("energy");
        if (energyEl == null || energyEl.isJsonNull()) return null;
        Double direct = asFiniteDouble(energyEl);
        if (direct != null) return direct;
        if (!energyEl.isJsonObject()) return null;
        JsonObject eo = energyEl.getAsJsonObject();

        // Check explicit amount/maxAmount first; NEVER sum across sides (shared buffer!).
        for (String k : CAP_ENERGY_KEYS) {
            Double v = asFiniteDouble(eo.get(k));
            if (v != null) return v;
        }
        JsonObject sides = getObject(eo, "sides");
        if (sides != null) {
            Double nullSide = extractEnergyFromSideObj(sides.get("null"));
            if (nullSide != null) return nullSide;
            Double max = null;
            for (Map.Entry<String, JsonElement> e : sides.entrySet()) {
                Double sv = extractEnergyFromSideObj(e.getValue());
                if (sv != null && (max == null || sv > max)) {
                    max = sv;
                }
            }
            return max;
        }
        return null;
    }

    private static Double extractEnergyFromSideObj(JsonElement el) {
        Double d = asFiniteDouble(el);
        if (d != null) return d;
        if (el != null && el.isJsonObject()) {
            JsonObject o = el.getAsJsonObject();
            for (String k : SIDE_ENERGY_KEYS) {
                Double v = asFiniteDouble(o.get(k));
                if (v != null) return v;
            }
        }
        return null;
    }

    private static Map<String, Double> extractNbtEnergyReadings(JsonObject snap, String path) {
        if (snap == null) return Collections.emptyMap();
        JsonObject nbt = extractNbtView(snap);

        if (!path.isEmpty()) {
            JsonElement el = queryEither(nbt, snap, path);
            Double v = asFiniteDouble(el);
            if (v == null && el != null && el.isJsonObject()) {
                v = extractNestedEnergyValue(el.getAsJsonObject());
            }
            return v != null ? Collections.singletonMap(path, v) : Collections.emptyMap();
        }

        Map<String, Double> out = null;
        for (String k : ENERGY_KEYS) {
            Double v = asFiniteDouble(nbt.get(k));
            if (v == null && nbt != snap) v = asFiniteDouble(snap.get(k));
            if (v != null) {
                if (out == null) out = new LinkedHashMap<>(8);
                out.put(k, v);
            }
        }

        // Mekanism EnergyContainers / energy_containers: [{stored:"12345.0"}]
        for (String mekKey : MEK_ENERGY_KEYS) {
            JsonElement mek = nbt.get(mekKey);
            if (mek != null && mek.isJsonArray()) {
                double sum = 0.0;
                boolean found = false;
                for (JsonElement elem : mek.getAsJsonArray()) {
                    if (elem.isJsonObject()) {
                        Double sv = asFiniteDouble(elem.getAsJsonObject().get("stored"));
                        if (sv != null) {
                            sum += sv;
                            found = true;
                        }
                    }
                }
                if (found) {
                    if (out == null) out = new LinkedHashMap<>(8);
                    out.put(mekKey, sum);
                }
            }
        }

        // Nested mod energy storages (pre-split segments -> zero regex/substring parsing)
        for (int i = 0; i < NESTED_ENERGY_SEGMENTS.length; i++) {
            Double v = asFiniteDouble(querySimplePath(nbt, NESTED_ENERGY_SEGMENTS[i]));
            if (v != null) {
                if (out == null) out = new LinkedHashMap<>(8);
                out.put(NESTED_ENERGY_PATHS[i], v);
            }
        }

        return out != null ? out : Collections.emptyMap();
    }

    private static Double extractNestedEnergyValue(JsonObject obj) {
        for (String k : ENERGY_KEYS) {
            Double v = asFiniteDouble(obj.get(k));
            if (v != null) return v;
        }
        return asFiniteDouble(obj.get("amount"));
    }

    private static ItemInventory extractCapabilityItems(JsonObject snap) {
        if (snap == null) return null;
        JsonObject caps = getObject(snap, "capabilities");
        if (caps == null) caps = getObject(snap, "caps");
        if (caps == null) return null;
        JsonObject items = getObject(caps, "items");
        if (items == null) items = getObject(caps, "item_handlers");
        if (items == null) return null;

        if (items.has("counts") && items.get("counts").isJsonObject()) {
            Map<String, Long> map = new LinkedHashMap<>();
            long total = 0;
            for (Map.Entry<String, JsonElement> e : items.getAsJsonObject("counts").entrySet()) {
                Long c = asFiniteLong(e.getValue());
                if (c != null && c > 0) {
                    map.merge(e.getKey(), c, Long::sum);
                    total += c;
                }
            }
            Long explicit = asFiniteLong(items.get("totalCount"));
            return new ItemInventory(explicit != null ? explicit : total, map);
        }
        if (items.has("slots") && items.get("slots").isJsonArray()) {
            return parseItemElement(items.get("slots"));
        }
        if (items.has("sides") && items.get("sides").isJsonObject()) {
            JsonObject sides = items.getAsJsonObject("sides");
            if (sides.has("null")) {
                return parseItemSide(sides.get("null"));
            }
            ItemInventory best = null;
            for (Map.Entry<String, JsonElement> e : sides.entrySet()) {
                ItemInventory inv = parseItemSide(e.getValue());
                if (inv != null && (best == null || inv.total > best.total)) {
                    best = inv;
                }
            }
            return best;
        }
        Long tc = asFiniteLong(items.get("totalCount"));
        if (tc != null) {
            return new ItemInventory(tc, Map.of());
        }
        return null;
    }

    private static ItemInventory parseItemSide(JsonElement el) {
        if (el == null || el.isJsonNull()) return null;
        if (el.isJsonArray()) return parseItemElement(el);
        if (el.isJsonObject()) {
            JsonObject o = el.getAsJsonObject();
            if (o.has("slots") && o.get("slots").isJsonArray()) return parseItemElement(o.get("slots"));
            if (o.has("counts") && o.get("counts").isJsonObject()) {
                Map<String, Long> map = new LinkedHashMap<>();
                long total = 0;
                for (Map.Entry<String, JsonElement> e : o.getAsJsonObject("counts").entrySet()) {
                    Long c = asFiniteLong(e.getValue());
                    if (c != null && c > 0) {
                        map.merge(e.getKey(), c, Long::sum);
                        total += c;
                    }
                }
                return new ItemInventory(total, map);
            }
            Long tc = asFiniteLong(o.get("totalCount"));
            if (tc != null) return new ItemInventory(tc, Map.of());
        }
        return null;
    }

    private static ItemInventory extractNbtItems(JsonObject snap, String path) {
        if (snap == null) return null;
        JsonObject nbt = extractNbtView(snap);
        if (!path.isEmpty()) {
            JsonElement el = queryEither(nbt, snap, path);
            if (el == null || el.isJsonNull()) return null;
            return parseItemElement(el);
        }
        Map<String, Long> combined = null;
        long[] total = null;
        boolean foundAny = false;
        for (String key : ITEM_CONTAINER_KEYS) {
            JsonElement el = nbt.has(key) ? nbt.get(key) : (nbt != snap ? snap.get(key) : null);
            if (el != null && !el.isJsonNull()) {
                foundAny = true;
                if (combined == null) {
                    combined = new LinkedHashMap<>(8);
                    total = new long[]{0L};
                }
                accumulateItems(el, combined, total, 0);
            }
        }
        if (!foundAny) return null;
        return (total[0] == 0L && combined.isEmpty())
                ? ItemInventory.EMPTY
                : new ItemInventory(total[0], combined);
    }

    private static ItemInventory parseItemElement(JsonElement el) {
        if (el == null || el.isJsonNull()) return null;
        Map<String, Long> counts = new LinkedHashMap<>(8);
        long[] total = {0L};
        accumulateItems(el, counts, total, 0);
        return (total[0] == 0L && counts.isEmpty())
                ? ItemInventory.EMPTY
                : new ItemInventory(total[0], counts);
    }

    private static void accumulateItems(JsonElement el, Map<String, Long> counts, long[] total, int depth) {
        if (el == null || el.isJsonNull() || depth > 5) return;
        if (el.isJsonArray()) {
            for (JsonElement child : el.getAsJsonArray()) {
                accumulateItems(child, counts, total, depth + 1);
            }
            return;
        }
        if (!el.isJsonObject()) return;
        JsonObject obj = el.getAsJsonObject();
        // Mekanism MC 26.4 BasicResourceContainer: { container: 1, stored: { type: { id: "minecraft:gravel" }, amount: 64 } }
        if (obj.has("stored") && obj.get("stored").isJsonObject()) {
            JsonObject stored = obj.getAsJsonObject("stored");
            JsonObject typeObj = getObject(stored, "type");
            if (typeObj != null && typeObj.has("id") && typeObj.get("id").isJsonPrimitive()) {
                String id = typeObj.get("id").getAsString();
                Long c = asFiniteLong(stored.get("amount"));
                if (c == null) c = asFiniteLong(stored.get("count"));
                if (c == null) c = asFiniteLong(stored.get("Count"));
                if (c != null && !id.isBlank() && !AIR_IDS.contains(normLower(id)) && c > 0) {
                    counts.merge(id, c, Long::sum);
                    total[0] += c;
                }
                return;
            }
            accumulateItems(stored, counts, total, depth + 1);
            return;
        }
        // Direct ItemStack representation: { id: "minecraft:gravel", count: 3 } (or Count)
        // Guard against container compounds that carry an "id" (e.g. BlockEntity id) alongside "Items"/"Contents".
        boolean hasCountField = obj.has("count") || obj.has("Count") || obj.has("amount");
        boolean looksLikeContainer = obj.has("Items") || obj.has("Contents");
        if (obj.has("id") && obj.get("id").isJsonPrimitive() && (hasCountField || !looksLikeContainer)) {
            String id = obj.get("id").getAsString();
            Long c = asFiniteLong(obj.get("count"));
            if (c == null) c = asFiniteLong(obj.get("Count"));
            if (c == null) c = asFiniteLong(obj.get("amount"));
            if (c == null) c = 1L;
            if (!id.isBlank() && !AIR_IDS.contains(normLower(id)) && c > 0) {
                counts.merge(id, c, Long::sum);
                total[0] += c;
            }
            return;
        }
        // EnderIO / RefinedStorage wrappers: { Stack: {...} } or { item: {...} } or { Item: {...} }
        for (String wrapper : ITEM_WRAPPER_KEYS) {
            if (obj.has(wrapper) && obj.get(wrapper).isJsonObject()) {
                accumulateItems(obj.get(wrapper), counts, total, depth + 1);
                return;
            }
        }
        // EnderIO Contents list, AE2 item0/item1 map, or nested container object
        if (obj.has("Contents")) {
            accumulateItems(obj.get("Contents"), counts, total, depth + 1);
            return;
        }
        if (obj.has("Items")) {
            accumulateItems(obj.get("Items"), counts, total, depth + 1);
            return;
        }
        for (Map.Entry<String, JsonElement> e : obj.entrySet()) {
            JsonElement v = e.getValue();
            if (v.isJsonObject() || v.isJsonArray()) {
                accumulateItems(v, counts, total, depth + 1);
            }
        }
    }

    private static FluidInventory extractCapabilityFluids(JsonObject snap) {
        if (snap == null) return null;
        JsonObject caps = getObject(snap, "capabilities");
        if (caps == null) caps = getObject(snap, "caps");
        if (caps == null) return null;
        JsonObject fluids = getObject(caps, "fluids");
        if (fluids == null) fluids = getObject(caps, "fluid_handlers");
        if (fluids == null) return null;

        if (fluids.has("amounts") && fluids.get("amounts").isJsonObject()) {
            Map<String, Long> map = new LinkedHashMap<>();
            long total = 0;
            for (Map.Entry<String, JsonElement> e : fluids.getAsJsonObject("amounts").entrySet()) {
                Long mb = asFiniteLong(e.getValue());
                if (mb != null && mb > 0) {
                    map.merge(e.getKey(), mb, Long::sum);
                    total += mb;
                }
            }
            Long explicit = asFiniteLong(fluids.get("totalMb"));
            return new FluidInventory(explicit != null ? explicit : total, map);
        }
        if (fluids.has("tanks") && fluids.get("tanks").isJsonArray()) {
            return parseFluidElement(fluids.get("tanks"));
        }
        if (fluids.has("sides") && fluids.get("sides").isJsonObject()) {
            JsonObject sides = fluids.getAsJsonObject("sides");
            if (sides.has("null")) {
                return parseFluidSide(sides.get("null"));
            }
            FluidInventory best = null;
            for (Map.Entry<String, JsonElement> e : sides.entrySet()) {
                FluidInventory inv = parseFluidSide(e.getValue());
                if (inv != null && (best == null || inv.totalMb > best.totalMb)) {
                    best = inv;
                }
            }
            return best;
        }
        Long mb = asFiniteLong(fluids.get("totalMb"));
        if (mb != null) return new FluidInventory(mb, Map.of());
        return null;
    }

    private static FluidInventory parseFluidSide(JsonElement el) {
        if (el == null || el.isJsonNull()) return null;
        if (el.isJsonArray()) return parseFluidElement(el);
        if (el.isJsonObject()) {
            JsonObject o = el.getAsJsonObject();
            if (o.has("tanks") && o.get("tanks").isJsonArray()) return parseFluidElement(o.get("tanks"));
            Long mb = asFiniteLong(o.get("totalMb"));
            if (mb != null) return new FluidInventory(mb, Map.of());
        }
        return null;
    }

    private static FluidInventory extractNbtFluids(JsonObject snap, String path) {
        if (snap == null) return null;
        JsonObject nbt = extractNbtView(snap);
        if (!path.isEmpty()) {
            JsonElement el = queryEither(nbt, snap, path);
            if (el == null || el.isJsonNull()) return null;
            return parseFluidElement(el);
        }
        Map<String, Long> amounts = null;
        long[] total = null;
        boolean found = false;
        for (String key : FLUID_CONTAINER_KEYS) {
            JsonElement el = nbt.has(key) ? nbt.get(key) : (nbt != snap ? snap.get(key) : null);
            if (el != null && !el.isJsonNull()) {
                found = true;
                if (amounts == null) {
                    amounts = new LinkedHashMap<>(4);
                    total = new long[]{0L};
                }
                accumulateFluidOrScalar(el, amounts, total);
            }
        }
        // Titanium / Industrial Foregoing: TitaniumData.{tank,latex,water,inputFluid,outputFluid}
        JsonObject tiData = getObject(nbt, "TitaniumData");
        if (tiData != null) {
            for (String tk : TITANIUM_FLUID_KEYS) {
                JsonElement el = tiData.get(tk);
                if (el != null && !el.isJsonNull()) {
                    found = true;
                    if (amounts == null) {
                        amounts = new LinkedHashMap<>(4);
                        total = new long[]{0L};
                    }
                    accumulateFluidOrScalar(el, amounts, total);
                }
            }
        }
        // Only fall back to bare root scalar amount/Amount/mb/mB when NO structured tank key matched (zero double-counting).
        if (!found) {
            for (String key : FLUID_SCALAR_FALLBACK_KEYS) {
                JsonElement el = nbt.has(key) ? nbt.get(key) : (nbt != snap ? snap.get(key) : null);
                if (el != null && !el.isJsonNull()) {
                    return parseFluidElement(el);
                }
            }
            return null;
        }
        return (total[0] == 0L && amounts.isEmpty())
                ? FluidInventory.EMPTY
                : new FluidInventory(total[0], amounts);
    }

    private static void accumulateFluidOrScalar(JsonElement el, Map<String, Long> amounts, long[] total) {
        Long scalar = asFiniteLong(el);
        if (scalar != null) {
            total[0] += Math.max(0L, scalar);
            return;
        }
        accumulateFluids(el, amounts, total, 0);
    }

    private static FluidInventory parseFluidElement(JsonElement el) {
        if (el == null || el.isJsonNull()) return null;
        Long scalar = asFiniteLong(el);
        if (scalar != null) {
            long v = Math.max(0L, scalar);
            return v == 0L ? FluidInventory.EMPTY : new FluidInventory(v, Map.of());
        }
        Map<String, Long> amounts = new LinkedHashMap<>(4);
        long[] total = {0L};
        accumulateFluids(el, amounts, total, 0);
        return (total[0] == 0L && amounts.isEmpty())
                ? FluidInventory.EMPTY
                : new FluidInventory(total[0], amounts);
    }

    private static void accumulateFluids(JsonElement el, Map<String, Long> amounts, long[] total, int depth) {
        if (el == null || el.isJsonNull() || depth > 5) return;
        if (el.isJsonArray()) {
            for (JsonElement child : el.getAsJsonArray()) {
                accumulateFluids(child, amounts, total, depth + 1);
            }
            return;
        }
        if (!el.isJsonObject()) return;
        JsonObject obj = el.getAsJsonObject();
        // Mekanism: { Tank: 0, stored: { id: "minecraft:water", amount: 24000 } }
        if (obj.has("stored") && obj.get("stored").isJsonObject()) {
            accumulateFluids(obj.get("stored"), amounts, total, depth + 1);
            return;
        }
        // Create Basin/Spout/FluidTank wrapper: { TankContent: { Variant: { fluid: "minecraft:lava" }, Amount: 1000 } }
        for (String wrapper : FLUID_WRAPPER_KEYS) {
            if (obj.has(wrapper) && obj.get(wrapper).isJsonObject()) {
                accumulateFluids(obj.get(wrapper), amounts, total, depth + 1);
                return;
            }
        }
        // Powah: { stacks: [ { id: "minecraft:lava", amount: 40000 } ] }
        if (obj.has("stacks") && obj.get("stacks").isJsonArray()) {
            accumulateFluids(obj.get("stacks"), amounts, total, depth + 1);
            return;
        }
        Long amt = asFiniteLong(obj.get("amount"));
        if (amt == null) amt = asFiniteLong(obj.get("Amount"));
        if (amt == null) amt = asFiniteLong(obj.get("mb"));
        if (amt == null) amt = asFiniteLong(obj.get("mB"));
        if (amt != null && amt > 0) {
            String fid = extractFluidId(obj);
            amounts.merge(fid, amt, Long::sum);
            total[0] += amt;
            return;
        }
        for (Map.Entry<String, JsonElement> e : obj.entrySet()) {
            JsonElement v = e.getValue();
            if (v.isJsonObject() || v.isJsonArray()) {
                accumulateFluids(v, amounts, total, depth + 1);
            }
        }
    }

    private static String extractFluidId(JsonObject obj) {
        String fid = JsonUtil.getString(obj, "id", "");
        if (!fid.isEmpty()) return fid;
        fid = JsonUtil.getString(obj, "FluidName", "");
        if (!fid.isEmpty()) return fid;
        // Mekanism MC 26.4 BasicResourceContainer: { stored: { type: { id: "minecraft:water" }, amount: 24000 } }
        JsonObject typeObj = getObject(obj, "type");
        if (typeObj != null) {
            String tf = JsonUtil.getString(typeObj, "id", "");
            if (!tf.isEmpty()) return tf;
        }
        // Create 26.4 Fabric-style fluid variant: { Variant: { fluid: "minecraft:lava" }, Amount: ... }
        JsonObject variant = getObject(obj, "Variant");
        if (variant != null) {
            String vf = JsonUtil.getString(variant, "fluid", "");
            if (vf.isEmpty()) vf = JsonUtil.getString(variant, "id", "");
            if (!vf.isEmpty()) return vf;
        }
        JsonElement fluidEl = obj.get("fluid");
        if (fluidEl != null && !fluidEl.isJsonNull()) {
            if (fluidEl.isJsonPrimitive()) {
                String fs = fluidEl.getAsString().trim();
                if (!fs.isEmpty()) return fs;
            } else if (fluidEl.isJsonObject()) {
                JsonObject fo = fluidEl.getAsJsonObject();
                String fs = JsonUtil.getString(fo, "id", "");
                if (fs.isEmpty()) fs = JsonUtil.getString(fo, "FluidName", "");
                if (!fs.isEmpty()) return fs;
            }
        }
        return "unknown";
    }

    private static boolean isAuthoritativeEmptyNbtContainer(JsonObject candidate, JsonObject reference) {
        if (candidate == null || reference == null) return false;
        if (!candidate.has("hasBlockEntity") || !JsonUtil.getBool(candidate, "hasBlockEntity", false)) return false;
        if (candidate.has("loaded") && !JsonUtil.getBool(candidate, "loaded", true)) return false;
        if (candidate.has("ok") && !JsonUtil.getBool(candidate, "ok", true)) return false;
        if (candidate.has("nbtError")) return false;
        if (JsonUtil.getBool(candidate, "nbtTruncated", false)) return false;
        String candBlock = extractBlockId(candidate);
        String refBlock = extractBlockId(reference);
        if (AIR_IDS.contains(normLower(candBlock)) || AIR_IDS.contains(normLower(refBlock))) return false;
        if (!matchesResourceId(candBlock, refBlock)) return false;
        JsonObject nbt = getObject(candidate, "nbt");
        return nbt != null && nbt.has("id") && !JsonUtil.getString(nbt, "id", "").isEmpty();
    }

    private static void appendMatchingItemSideComparisons(
            JsonObject beforeData, JsonObject afterData, List<ItemComparison> attempts) {
        JsonObject bSides = getCapabilitySides(beforeData, "items", "item_handlers");
        JsonObject aSides = getCapabilitySides(afterData, "items", "item_handlers");
        if (bSides == null || aSides == null) return;
        for (String side : CAP_SIDE_NAMES) {
            if (!bSides.has(side) || !aSides.has(side)) continue;
            ItemInventory bi = parseItemSide(bSides.get(side));
            ItemInventory ai = parseItemSide(aSides.get(side));
            if (bi != null && ai != null) {
                attempts.add(new ItemComparison("capabilities.sides." + side, bi, ai, true, true));
            }
        }
    }

    private static void appendMatchingFluidSideComparisons(
            JsonObject beforeData, JsonObject afterData, List<FluidComparison> attempts) {
        JsonObject bSides = getCapabilitySides(beforeData, "fluids", "fluid_handlers");
        JsonObject aSides = getCapabilitySides(afterData, "fluids", "fluid_handlers");
        if (bSides == null || aSides == null) return;
        for (String side : CAP_SIDE_NAMES) {
            if (!bSides.has(side) || !aSides.has(side)) continue;
            FluidInventory bi = parseFluidSide(bSides.get(side));
            FluidInventory ai = parseFluidSide(aSides.get(side));
            if (bi != null && ai != null) {
                attempts.add(new FluidComparison("capabilities.sides." + side, bi, ai, true, true));
            }
        }
    }

    private static void appendMatchingEnergySidePairs(
            JsonObject beforeData, JsonObject afterData, List<NamedDoublePair> pairs) {
        JsonObject bSides = getCapabilitySides(beforeData, "energy", "energy");
        JsonObject aSides = getCapabilitySides(afterData, "energy", "energy");
        if (bSides == null || aSides == null) return;
        for (String side : CAP_SIDE_NAMES) {
            if (!bSides.has(side) || !aSides.has(side)) continue;
            Double bv = extractEnergyFromSideObj(bSides.get(side));
            Double av = extractEnergyFromSideObj(aSides.get(side));
            if (bv != null && av != null) {
                pairs.add(new NamedDoublePair("capabilities", "capabilities.energy.sides." + side, bv, av));
            }
        }
    }

    private static JsonObject getCapabilitySides(JsonObject snap, String primaryKey, String altKey) {
        if (snap == null) return null;
        JsonObject caps = getObject(snap, "capabilities");
        if (caps == null) caps = getObject(snap, "caps");
        if (caps == null) return null;
        JsonObject section = getObject(caps, primaryKey);
        if (section == null && !altKey.equals(primaryKey)) {
            section = getObject(caps, altKey);
        }
        return getObject(section, "sides");
    }

    private static JsonObject evalNeutronCollectorProgress(
            JsonObject beforeData, JsonObject afterData, String path, String expected, String dir, JsonObject details) {
        if (beforeData == null || afterData == null) return null;
        String blockId = normLower(extractBlockId(afterData));
        if (!blockId.contains("neutron_collector")) return null;
        String beforeBlockId = normLower(extractBlockId(beforeData));
        if (!beforeBlockId.isEmpty() && !beforeBlockId.equals(blockId)) return null;
        JsonObject bNbt = extractNbtView(beforeData);
        JsonObject aNbt = extractNbtView(afterData);
        for (String pk : NEUTRON_PROGRESS_KEYS) {
            Double bv = asFiniteDouble(bNbt.get(pk));
            Double av = asFiniteDouble(aNbt.get(pk));
            if (bv != null && av != null) {
                boolean drain = "drain".equals(dir);
                double delta = av - bv;
                boolean pass = drain ? (av < bv) : (av > bv);
                details.addProperty("scalarPath", pk);
                details.addProperty("collectorProgress", true);
                return proofResult(pass, "item_delta", dir, path, expected, bv, av, delta,
                        "nbt", String.format(Locale.ROOT, "Neutron Collector '%s': %.0f -> %.0f (delta=%+.0f)", pk, bv, av, delta),
                        details);
            }
        }
        return null;
    }

    private static void attachSnapshotDiagnostics(JsonObject result, JsonObject beforeData, JsonObject afterData) {
        if (result == null || JsonUtil.getBool(result, "passed", false)) return;
        JsonObject details = getObject(result, "details");
        if (details == null) {
            details = new JsonObject();
            result.add("details", details);
        }
        if (beforeData != null && beforeData.has("nbtError")) {
            details.addProperty("beforeNbtError", JsonUtil.getString(beforeData, "nbtError", ""));
        }
        if (afterData != null && afterData.has("nbtError")) {
            details.addProperty("afterNbtError", JsonUtil.getString(afterData, "nbtError", ""));
        }
        if (JsonUtil.getBool(afterData, "nbtTruncated", false)) {
            details.addProperty("afterNbtTruncated", true);
        }
    }

    private static Map<String, Double> extractPressureReadings(JsonObject snap, String path) {
        if (snap == null) return Collections.emptyMap();
        JsonObject nbt = extractNbtView(snap);
        if (!path.isEmpty()) {
            Double v = asFiniteDouble(queryEither(nbt, snap, path));
            return v != null ? Collections.singletonMap(path, v) : Collections.emptyMap();
        }
        Map<String, Double> out = null;
        for (String k : PRESSURE_KEYS) {
            Double v = asFiniteDouble(nbt.get(k));
            if (v == null && nbt != snap) v = asFiniteDouble(snap.get(k));
            if (v != null) {
                if (out == null) out = new LinkedHashMap<>(4);
                out.put(k, v);
            }
        }
        for (int i = 0; i < NESTED_PRESSURE_SEGMENTS.length; i++) {
            Double v = asFiniteDouble(querySimplePath(nbt, NESTED_PRESSURE_SEGMENTS[i]));
            if (v != null) {
                if (out == null) out = new LinkedHashMap<>(4);
                out.put(NESTED_PRESSURE_PATHS[i], v);
            }
        }
        return out != null ? out : Collections.emptyMap();
    }

    // -------------------------------------------------------------------------
    // Generic JSON & matching helpers
    // -------------------------------------------------------------------------

    private static JsonElement querySimplePath(JsonElement root, String[] segments) {
        JsonElement cur = root;
        for (int i = 0; i < segments.length; i++) {
            if (cur == null || !cur.isJsonObject()) return null;
            cur = cur.getAsJsonObject().get(segments[i]);
        }
        return cur;
    }

    /** Dot/bracket path lookup on a {@link JsonElement} (e.g. {@code "FluidTanks[0].stored.amount"}). */
    public static JsonElement queryJsonPath(JsonElement root, String dotPath) {
        if (root == null || dotPath == null) {
            return root;
        }
        int len = dotPath.length();
        int start = 0;
        while (start < len && dotPath.charAt(start) <= ' ') start++;
        int end = len;
        while (end > start && dotPath.charAt(end - 1) <= ' ') end--;
        if (start == end) {
            return root;
        }

        // Fast path: single key segment with no '.' and no '[' (most common case).
        int firstDot = dotPath.indexOf('.', start);
        int firstBr = dotPath.indexOf('[', start);
        if ((firstDot < 0 || firstDot >= end) && (firstBr < 0 || firstBr >= end)) {
            if (root.isJsonObject()) {
                String key = (start == 0 && end == len) ? dotPath : dotPath.substring(start, end);
                return root.getAsJsonObject().get(key);
            }
            if (root.isJsonArray()) {
                int idx = parseNonNegativeInt(dotPath, start, end);
                if (idx < 0) return null;
                JsonArray arr = root.getAsJsonArray();
                return idx < arr.size() ? arr.get(idx) : null;
            }
            return null;
        }

        JsonElement cur = root;
        int segStart = start;
        while (segStart <= end) {
            if (cur == null || cur.isJsonNull()) return null;
            int dot = dotPath.indexOf('.', segStart);
            int segEnd = (dot < 0 || dot >= end) ? end : dot;

            int pStart = segStart;
            int pEnd = segEnd;
            while (pStart < pEnd && dotPath.charAt(pStart) <= ' ') pStart++;
            while (pEnd > pStart && dotPath.charAt(pEnd - 1) <= ' ') pEnd--;

            while (pStart < pEnd) {
                while (pStart < pEnd && dotPath.charAt(pStart) <= ' ') pStart++;
                if (pStart >= pEnd) break;
                if (cur == null || cur.isJsonNull()) return null;
                int br = dotPath.indexOf('[', pStart);
                if (br >= 0 && br < pEnd) {
                    if (br > pStart) {
                        if (!cur.isJsonObject()) return null;
                        cur = cur.getAsJsonObject().get(trimmedSlice(dotPath, pStart, br));
                        pStart = br;
                    } else {
                        int close = dotPath.indexOf(']', pStart + 1);
                        if (close < 0 || close >= pEnd) return null;
                        int idx = parseNonNegativeIntTrimmed(dotPath, pStart + 1, close);
                        if (idx < 0 || !cur.isJsonArray()) return null;
                        JsonArray arr = cur.getAsJsonArray();
                        if (idx >= arr.size()) return null;
                        cur = arr.get(idx);
                        pStart = close + 1;
                    }
                } else {
                    if (cur.isJsonObject()) {
                        cur = cur.getAsJsonObject().get(dotPath.substring(pStart, pEnd));
                    } else if (cur.isJsonArray()) {
                        int idx = parseNonNegativeInt(dotPath, pStart, pEnd);
                        if (idx < 0) return null;
                        JsonArray arr = cur.getAsJsonArray();
                        cur = idx < arr.size() ? arr.get(idx) : null;
                    } else {
                        return null;
                    }
                    pStart = pEnd;
                }
            }
            if (dot < 0 || dot >= end) break;
            segStart = dot + 1;
        }
        return cur;
    }

    private static int parseNonNegativeIntTrimmed(String s, int start, int end) {
        while (start < end && s.charAt(start) <= ' ') start++;
        while (end > start && s.charAt(end - 1) <= ' ') end--;
        return parseNonNegativeInt(s, start, end);
    }

    private static int parseNonNegativeInt(String s, int start, int end) {
        if (start >= end) return -1;
        int val = 0;
        for (int i = start; i < end; i++) {
            char c = s.charAt(i);
            if (c < '0' || c > '9') return -1;
            if (val > 214_748_364) return -1;
            int next = val * 10 + (c - '0');
            if (next < 0) return -1;
            val = next;
        }
        return val;
    }

    private static String trimmedSlice(String s, int start, int end) {
        while (start < end && s.charAt(start) <= ' ') start++;
        while (end > start && s.charAt(end - 1) <= ' ') end--;
        return start == end ? "" : s.substring(start, end);
    }

    private static JsonElement queryEither(JsonObject nbt, JsonObject snap, String path) {
        JsonElement el = queryJsonPath(nbt, path);
        if (el != null && !el.isJsonNull()) return el;
        return queryJsonPath(snap, path);
    }

    private static Double findExactKeyNumberRecursive(JsonObject obj, String[] keys, int maxDepth) {
        if (obj == null || maxDepth <= 0) return null;
        for (Map.Entry<String, JsonElement> e : obj.entrySet()) {
            JsonElement v = e.getValue();
            if (v != null && v.isJsonObject()) {
                JsonObject child = v.getAsJsonObject();
                for (String k : keys) {
                    Double num = asFiniteDouble(child.get(k));
                    if (num != null) return num;
                }
                Double deep = findExactKeyNumberRecursive(child, keys, maxDepth - 1);
                if (deep != null) return deep;
            }
        }
        return null;
    }

    private static boolean matchesResourceId(String actual, String expected) {
        if (actual == null || expected == null) return false;
        int aStart = 0;
        int aEnd = actual.length();
        while (aStart < aEnd && actual.charAt(aStart) <= ' ') aStart++;
        while (aEnd > aStart && actual.charAt(aEnd - 1) <= ' ') aEnd--;
        int eStart = 0;
        int eEnd = expected.length();
        while (eStart < eEnd && expected.charAt(eStart) <= ' ') eStart++;
        while (eEnd > eStart && expected.charAt(eEnd - 1) <= ' ') eEnd--;

        int aLen = aEnd - aStart;
        int eLen = eEnd - eStart;
        if (aLen == 0 || eLen == 0) return false;

        boolean nonAscii = false;
        boolean eHasColon = false;
        for (int i = eStart; i < eEnd; i++) {
            char c = expected.charAt(i);
            if (c == ':') eHasColon = true;
            if (c >= 128) nonAscii = true;
        }
        if (!nonAscii) {
            for (int i = aStart; i < aEnd; i++) {
                if (actual.charAt(i) >= 128) {
                    nonAscii = true;
                    break;
                }
            }
        }
        if (nonAscii) {
            String a = normLower(actual);
            String e = normLower(expected);
            if (a.equals(e)) return true;
            return !e.contains(":") && a.endsWith(":" + e);
        }

        if (aLen == eLen && equalsIgnoreCaseAsciiRange(actual, aStart, expected, eStart, eLen)) {
            return true;
        }
        if (!eHasColon && aLen > eLen && actual.charAt(aEnd - eLen - 1) == ':') {
            return equalsIgnoreCaseAsciiRange(actual, aEnd - eLen, expected, eStart, eLen);
        }
        return false;
    }

    private static boolean equalsIgnoreCaseAsciiRange(String a, int aOff, String b, int bOff, int len) {
        for (int i = 0; i < len; i++) {
            char ca = a.charAt(aOff + i);
            char cb = b.charAt(bOff + i);
            if (ca == cb) continue;
            if (ca >= 'A' && ca <= 'Z') ca = (char) (ca + 32);
            if (cb >= 'A' && cb <= 'Z') cb = (char) (cb + 32);
            if (ca != cb) return false;
        }
        return true;
    }

    private static boolean containsIgnoreCaseAscii(String hay, String needleLower) {
        if (hay == null || needleLower == null) return false;
        int nLen = needleLower.length();
        int maxStart = hay.length() - nLen;
        if (maxStart < 0) return false;
        char first = needleLower.charAt(0);
        for (int i = 0; i <= maxStart; i++) {
            char c = hay.charAt(i);
            if (c >= 'A' && c <= 'Z') c = (char) (c + 32);
            if (c != first) continue;
            boolean match = true;
            for (int j = 1; j < nLen; j++) {
                char hj = hay.charAt(i + j);
                if (hj >= 'A' && hj <= 'Z') hj = (char) (hj + 32);
                if (hj != needleLower.charAt(j)) {
                    match = false;
                    break;
                }
            }
            if (match) return true;
        }
        return false;
    }

    private static boolean endsWithIgnoreCaseAscii(String s, String suffixLower) {
        if (s == null || suffixLower == null) return false;
        int end = s.length();
        while (end > 0 && s.charAt(end - 1) <= ' ') end--;
        int sLen = suffixLower.length();
        if (end < sLen) return false;
        int off = end - sLen;
        for (int i = 0; i < sLen; i++) {
            char c = s.charAt(off + i);
            if (c >= 'A' && c <= 'Z') c = (char) (c + 32);
            if (c != suffixLower.charAt(i)) return false;
        }
        return true;
    }

    private static String normalizeDirection(String direction) {
        String d = normLower(direction);
        if (d.isEmpty() || "increase".equals(d) || "inc".equals(d) || "up".equals(d) || "gain".equals(d)) {
            return "increase";
        }
        if ("drain".equals(d) || "decrease".equals(d) || "dec".equals(d) || "down".equals(d)) {
            return "drain";
        }
        return null;
    }

    private static Double asFiniteDouble(JsonElement el) {
        if (el == null || el.isJsonNull() || !el.isJsonPrimitive()) return null;
        JsonPrimitive p = el.getAsJsonPrimitive();
        if (p.isBoolean()) return null;
        double v;
        if (p.isNumber()) {
            v = p.getAsDouble();
        } else if (p.isString()) {
            String s = p.getAsString().trim();
            if (s.isEmpty()) return null;
            // Strip NBT numeric type suffixes (e.g. "128.0f", "1000L", "1b", "2s", "3.5d")
            char last = s.charAt(s.length() - 1);
            if (s.length() > 1 && "bBsSlLfFdD".indexOf(last) >= 0) {
                s = s.substring(0, s.length() - 1);
            }
            try {
                v = Double.parseDouble(s);
            } catch (NumberFormatException e) {
                return null;
            }
        } else {
            return null;
        }
        return Double.isFinite(v) ? v : null;
    }

    private static Long asFiniteLong(JsonElement el) {
        if (el == null || el.isJsonNull() || !el.isJsonPrimitive()) return null;
        JsonPrimitive p = el.getAsJsonPrimitive();
        if (p.isBoolean()) return null;
        if (p.isNumber()) {
            try {
                return p.getAsLong();
            } catch (Exception e) {
                Double d = asFiniteDouble(el);
                return d != null ? Math.round(d) : null;
            }
        }
        Double d = asFiniteDouble(el);
        return d != null ? Math.round(d) : null;
    }

    private static Boolean asStrictTruthyFlag(JsonElement el) {
        if (el == null || el.isJsonNull() || !el.isJsonPrimitive()) return null;
        JsonPrimitive p = el.getAsJsonPrimitive();
        if (p.isBoolean()) return p.getAsBoolean();
        if (p.isNumber()) {
            double d = p.getAsDouble();
            if (!Double.isFinite(d)) return false;
            return d != 0.0;
        }
        String s = normLower(p.getAsString());
        if (s.isEmpty()) return false;
        if ("true".equals(s) || "1".equals(s) || "1b".equals(s) || "yes".equals(s) || "on".equals(s)) {
            return true;
        }
        if ("false".equals(s) || "0".equals(s) || "0b".equals(s) || "no".equals(s) || "off".equals(s) || "none".equals(s)) {
            return false;
        }
        return null;
    }

    private static String asString(JsonElement el) {
        if (el == null || el.isJsonNull()) return "";
        return el.isJsonPrimitive() ? el.getAsString() : el.toString();
    }

    private static JsonObject getObject(JsonObject parent, String key) {
        if (parent == null || !parent.has(key)) return null;
        JsonElement el = parent.get(key);
        return (el != null && el.isJsonObject()) ? el.getAsJsonObject() : null;
    }

    private static String normLower(String s) {
        if (s == null) return "";
        int len = s.length();
        int start = 0;
        while (start < len && s.charAt(start) <= ' ') start++;
        int end = len;
        while (end > start && s.charAt(end - 1) <= ' ') end--;
        if (start == end) return "";
        boolean needsLower = false;
        for (int i = start; i < end; i++) {
            char c = s.charAt(i);
            if ((c >= 'A' && c <= 'Z') || c >= 128) {
                needsLower = true;
                break;
            }
        }
        if (!needsLower) {
            return (start == 0 && end == len) ? s : s.substring(start, end);
        }
        return s.substring(start, end).toLowerCase(Locale.ROOT);
    }

    private static String fmtNum(Double v) {
        return v == null ? "null" : String.format(Locale.ROOT, "%.2f", v);
    }

    private static JsonObject proofResult(
            boolean passed,
            String proofType,
            String direction,
            String nbtPath,
            String expectedItem,
            Double beforeValue,
            Double afterValue,
            Double delta,
            String source,
            String reason,
            JsonObject details
    ) {
        JsonObject o = new JsonObject();
        o.addProperty("passed", passed);
        o.addProperty("proofType", proofType);
        o.addProperty("direction", direction);
        o.addProperty("nbtPath", nbtPath);
        o.addProperty("expectedItem", expectedItem);
        if (beforeValue != null && Double.isFinite(beforeValue)) {
            o.addProperty("beforeValue", beforeValue);
        } else {
            o.add("beforeValue", JsonNull.INSTANCE);
        }
        if (afterValue != null && Double.isFinite(afterValue)) {
            o.addProperty("afterValue", afterValue);
        } else {
            o.add("afterValue", JsonNull.INSTANCE);
        }
        if (delta != null && Double.isFinite(delta)) {
            o.addProperty("delta", delta);
        } else {
            o.add("delta", JsonNull.INSTANCE);
        }
        o.addProperty("source", source != null ? source : "none");
        o.addProperty("reason", reason != null ? reason : "");
        o.add("details", details != null ? details : new JsonObject());
        return o;
    }

    // -------------------------------------------------------------------------
    // Manifest loading (pure Java static helpers)
    // -------------------------------------------------------------------------

    /**
     * Loads and normalizes {@code manifest_part1.json} and {@code manifest_part2.json} from disk.
     */
    public static JsonObject loadManifestFiles(Path part1Path, Path part2Path, boolean includeChecks) throws IOException {
        List<ManifestSource> sources = new ArrayList<>();
        if (part1Path != null && Files.isRegularFile(part1Path)) {
            sources.add(new ManifestSource(1, part1Path.toString(), readJsonFile(part1Path)));
        }
        if (part2Path != null && Files.isRegularFile(part2Path)) {
            sources.add(new ManifestSource(2, part2Path.toString(), readJsonFile(part2Path)));
        }
        if (sources.isEmpty()) {
            throw new IOException("No manifest files found (part1=" + part1Path + ", part2=" + part2Path + ")");
        }
        return parseManifestBundle(sources).toJson(null, null, includeChecks);
    }

    private static JsonObject readJsonFile(Path path) throws IOException {
        try (Reader r = Files.newBufferedReader(path, StandardCharsets.UTF_8)) {
            return JsonParser.parseReader(r).getAsJsonObject();
        }
    }

    private static ManifestBundle parseManifestBundle(List<ManifestSource> sources) {
        List<FactoryEntry> entries = new ArrayList<>();
        Map<String, Integer> proofCounts = new LinkedHashMap<>();
        int part1Count = 0;
        int part2Count = 0;
        int totalChecks = 0;
        int totalGuiTargets = 0;
        List<String> sourceNames = new ArrayList<>();

        for (ManifestSource src : sources) {
            sourceNames.add(src.origin);
            JsonObject root = src.json;
            int part = JsonUtil.getInt(root, "part", src.defaultPart);
            int floorY = JsonUtil.getInt(root, "floor_y", -60);
            JsonArray arr = root.has("schematics") && root.get("schematics").isJsonArray()
                    ? root.getAsJsonArray("schematics") : new JsonArray();

            for (JsonElement el : arr) {
                if (!el.isJsonObject()) continue;
                JsonObject s = el.getAsJsonObject();
                String name = JsonUtil.getString(s, "name", "");
                String district = JsonUtil.getString(s, "district", "");
                String mod = JsonUtil.getString(s, "mod", "");
                int gridX = JsonUtil.getInt(s, "grid_x", 0);
                int gridZ = JsonUtil.getInt(s, "grid_z", 0);
                JsonArray size = s.has("size") && s.get("size").isJsonArray() ? s.getAsJsonArray("size") : new JsonArray();
                JsonArray postCmds = s.has("post_place_cmds") && s.get("post_place_cmds").isJsonArray()
                        ? s.getAsJsonArray("post_place_cmds") : new JsonArray();
                JsonArray postClicks = s.has("post_place_right_clicks") && s.get("post_place_right_clicks").isJsonArray()
                        ? s.getAsJsonArray("post_place_right_clicks") : new JsonArray();

                List<JsonObject> checks = new ArrayList<>();
                if (s.has("machines_to_verify") && s.get("machines_to_verify").isJsonArray()) {
                    for (JsonElement mEl : s.getAsJsonArray("machines_to_verify")) {
                        if (!mEl.isJsonObject()) continue;
                        JsonObject raw = mEl.getAsJsonObject();
                        FactoryCheckSpec spec = FactoryCheckSpec.fromJson(raw);
                        JsonObject norm = spec.toJson();
                        norm.addProperty("worldX", gridX + spec.dx());
                        norm.addProperty("worldY", floorY + spec.dy());
                        norm.addProperty("worldZ", gridZ + spec.dz());
                        if (raw.has("blockstate_check")) {
                            norm.addProperty("blockstate_check", JsonUtil.getString(raw, "blockstate_check", ""));
                        }
                        if (raw.has("allow_equilibrated_min")) {
                            norm.addProperty("allow_equilibrated_min", JsonUtil.getDouble(raw, "allow_equilibrated_min", 0.0));
                        }
                        checks.add(norm);
                        totalChecks++;
                        String pt = normLower(spec.proofType());
                        proofCounts.merge(pt, 1, Integer::sum);
                    }
                }

                List<JsonObject> guiTargets = new ArrayList<>();
                if (s.has("gui_targets") && s.get("gui_targets").isJsonArray()) {
                    for (JsonElement gEl : s.getAsJsonArray("gui_targets")) {
                        if (!gEl.isJsonObject()) continue;
                        JsonObject g = gEl.getAsJsonObject().deepCopy();
                        int dx = JsonUtil.getInt(g, "dx", 0);
                        int dy = JsonUtil.getInt(g, "dy", 0);
                        int dz = JsonUtil.getInt(g, "dz", 0);
                        g.addProperty("worldX", gridX + dx);
                        g.addProperty("worldY", floorY + dy);
                        g.addProperty("worldZ", gridZ + dz);
                        guiTargets.add(g);
                        totalGuiTargets++;
                    }
                }

                entries.add(new FactoryEntry(name, part, district, mod, floorY, gridX, gridZ,
                        size.deepCopy(), postCmds.deepCopy(), postClicks.deepCopy(), checks, guiTargets));
                if (part == 1) part1Count++;
                else if (part == 2) part2Count++;
            }
        }

        return new ManifestBundle(entries, sourceNames, part1Count, part2Count,
                totalChecks, totalGuiTargets, proofCounts);
    }

    private ManifestBundle resolveAndLoadManifest(JsonObject params) throws IOException {
        String explicitP1 = JsonUtil.getString(params, "part1", "").trim();
        String explicitP2 = JsonUtil.getString(params, "part2", "").trim();
        String explicitDir = JsonUtil.getString(params, "dir", "").trim();

        List<Path> candidateDirs = new ArrayList<>();
        if (!explicitDir.isEmpty()) candidateDirs.add(Path.of(explicitDir));

        String sysProp = System.getProperty("oalgomind.schematicsDir");
        if (sysProp != null && !sysProp.isBlank()) candidateDirs.add(Path.of(sysProp.trim()));

        String envDir = System.getenv("OALGOMIND_SCHEMATICS_DIR");
        if (envDir != null && !envDir.isBlank()) candidateDirs.add(Path.of(envDir.trim()));

        try {
            Path gameDir = LiveWorldBridge.getGameDirectory();
            if (gameDir != null) {
                candidateDirs.add(gameDir.resolve("schematics"));
                candidateDirs.add(gameDir.resolve("oalgomind").resolve("schematics"));
                if (gameDir.getParent() != null) {
                    candidateDirs.add(gameDir.getParent().resolve("schematics"));
                }
            }
        } catch (LinkageError | RuntimeException ignored) {
            // Headless unit test environment
        }

        candidateDirs.add(Path.of("schematics"));
        candidateDirs.add(Path.of("..").resolve("schematics"));

        Path p1 = !explicitP1.isEmpty() ? Path.of(explicitP1) : null;
        Path p2 = !explicitP2.isEmpty() ? Path.of(explicitP2) : null;

        if (p1 == null || p2 == null) {
            for (Path dir : candidateDirs) {
                Path c1 = dir.resolve("manifest_part1.json");
                Path c2 = dir.resolve("manifest_part2.json");
                if (p1 == null && Files.isRegularFile(c1)) p1 = c1;
                if (p2 == null && Files.isRegularFile(c2)) p2 = c2;
                if (p1 != null && p2 != null) break;
            }
        }

        List<ManifestSource> sources = new ArrayList<>();
        if (p1 != null && Files.isRegularFile(p1)) {
            sources.add(new ManifestSource(1, p1.toAbsolutePath().normalize().toString(), readJsonFile(p1)));
        } else {
            JsonObject res = readClasspathJson("/schematics/manifest_part1.json");
            if (res != null) sources.add(new ManifestSource(1, "classpath:/schematics/manifest_part1.json", res));
        }

        if (p2 != null && Files.isRegularFile(p2)) {
            sources.add(new ManifestSource(2, p2.toAbsolutePath().normalize().toString(), readJsonFile(p2)));
        } else {
            JsonObject res = readClasspathJson("/schematics/manifest_part2.json");
            if (res != null) sources.add(new ManifestSource(2, "classpath:/schematics/manifest_part2.json", res));
        }

        if (sources.isEmpty()) {
            throw new IOException("Could not locate manifest_part1.json or manifest_part2.json in " + candidateDirs);
        }

        ManifestBundle bundle = parseManifestBundle(sources);
        cachedManifest.set(bundle);
        return bundle;
    }

    private static JsonObject readClasspathJson(String resourcePath) {
        try (InputStream is = FactoryVerifier.class.getResourceAsStream(resourcePath)) {
            if (is == null) return null;
            try (Reader r = new InputStreamReader(is, StandardCharsets.UTF_8)) {
                return JsonParser.parseReader(r).getAsJsonObject();
            }
        } catch (Exception e) {
            return null;
        }
    }

    // -------------------------------------------------------------------------
    // Live RPC handlers
    // -------------------------------------------------------------------------

    private JsonObject rpcLoadManifest(JsonObject params) {
        try {
            ManifestBundle bundle = resolveAndLoadManifest(params);
            String factoryFilter = JsonUtil.getString(params, "factory", "").trim();
            String districtFilter = JsonUtil.getString(params, "district", "").trim();
            boolean includeChecks = JsonUtil.getBool(params, "includeChecks", true);
            return bundle.toJson(factoryFilter, districtFilter, includeChecks);
        } catch (Exception e) {
            return JsonUtil.err("MANIFEST_ERROR", "Failed to load factory manifests: " + e.getMessage());
        }
    }

    private JsonObject rpcSnapshot(JsonObject params) {
        if (params == null || !params.has("x") || !params.has("y") || !params.has("z")) {
            return JsonUtil.err("INVALID_PARAMS", "Required parameters: x, y, z");
        }
        int x = JsonUtil.getInt(params, "x", 0);
        int y = JsonUtil.getInt(params, "y", 0);
        int z = JsonUtil.getInt(params, "z", 0);
        String dim = JsonUtil.getString(params, "dimension", "").trim();
        return captureSnapshot(x, y, z, dim);
    }

    /**
     * Captures a live snapshot of blockstate, BlockEntity NBT (authoritative integrated server
     * when available), and NeoForge 26.4 Transfer API capabilities at {@code (x,y,z)}.
     */
    public JsonObject captureSnapshot(int x, int y, int z, String dimension) {
        JsonObject snapshot = LiveWorldBridge.capture(x, y, z, dimension);

        // If RaycastInspector RPCs are registered, enrich snapshot when native capture missed fields.
        if (!snapshot.has("nbt") || getObject(snapshot, "nbt") == null) {
            enrichFromRaycastRpc("raycast.block_entity", x, y, z, dimension, snapshot, true);
        }
        if (!snapshot.has("capabilities") || getObject(snapshot, "capabilities") == null) {
            enrichFromRaycastRpc("raycast.capabilities", x, y, z, dimension, snapshot, false);
        }
        return snapshot;
    }

    private void enrichFromRaycastRpc(
            String rpcName, int x, int y, int z, String dimension, JsonObject target, boolean isBlockEntity) {
        Optional<RpcHandler> handler = context.getRpc(rpcName);
        if (handler.isEmpty()) return;
        try {
            JsonObject req = new JsonObject();
            req.addProperty("x", x);
            req.addProperty("y", y);
            req.addProperty("z", z);
            if (dimension != null && !dimension.isEmpty()) {
                req.addProperty("dimension", dimension);
            }
            JsonObject resp = handler.get().handle(req);
            if (resp == null || !JsonUtil.getBool(resp, "ok", false)) return;
            if (isBlockEntity) {
                if (resp.has("nbt") && resp.get("nbt").isJsonObject()) {
                    target.add("nbt", resp.getAsJsonObject("nbt").deepCopy());
                }
                if (!target.has("blockId") && resp.has("blockId")) {
                    target.addProperty("blockId", JsonUtil.getString(resp, "blockId", ""));
                }
                if (!target.has("properties") && resp.has("properties") && resp.get("properties").isJsonObject()) {
                    target.add("properties", resp.getAsJsonObject("properties").deepCopy());
                }
            } else {
                if (resp.has("capabilities") && resp.get("capabilities").isJsonObject()) {
                    target.add("capabilities", resp.getAsJsonObject("capabilities").deepCopy());
                } else {
                    JsonObject caps = new JsonObject();
                    if (resp.has("items")) caps.add("items", resp.get("items").deepCopy());
                    if (resp.has("fluids")) caps.add("fluids", resp.get("fluids").deepCopy());
                    if (resp.has("energy")) caps.add("energy", resp.get("energy").deepCopy());
                    if (!caps.isEmpty()) target.add("capabilities", caps);
                }
            }
        } catch (Exception ignored) {
            // Enrichment is best-effort; direct LiveWorldBridge remains primary.
        }
    }

    private JsonObject rpcVerify(JsonObject params) {
        try {
            VerifyPlan plan = buildVerifyPlan(params);
            boolean async = JsonUtil.getBool(params, "async", false);

            if (async) {
                Optional<?> tmOpt = resolveTaskManager();
                if (tmOpt.isEmpty()) {
                    return JsonUtil.err("NO_TASK_MANAGER", "async=true requested but TaskManager is not registered");
                }
                FactoryVerifyTask task = new FactoryVerifyTask(this, plan);
                String taskId = submitToTaskManager(tmOpt.get(), task);
                JsonObject out = JsonUtil.ok();
                out.addProperty("async", true);
                out.addProperty("taskId", taskId);
                out.addProperty("factory", plan.factoryName);
                out.addProperty("checkCount", plan.checks.size());
                out.addProperty("guiTargetCount", plan.guiTargets.size());
                out.addProperty("waitTicks", plan.waitTicks);
                return out;
            }

            if (plan.waitTicks > 0 && LiveWorldBridge.isOnClientOrServerThread()) {
                return JsonUtil.err("MAIN_THREAD_BLOCKED",
                        "Cannot synchronously sleep waitTicks on Minecraft thread; pass async=true");
            }

            // BEFORE phase
            List<JsonObject> beforeSnaps = captureAll(plan);

            // WAIT N ticks (use real server tick count in singleplayer so slow TPS still gets genuine ticks!)
            int waitedTicks = waitTicks(plan.waitTicks);

            // AFTER phase
            List<JsonObject> afterSnaps = captureAll(plan);

            return buildVerifyReport(plan, beforeSnaps, afterSnaps, waitedTicks);
        } catch (IllegalArgumentException e) {
            return JsonUtil.err("INVALID_PARAMS", e.getMessage());
        } catch (Exception e) {
            LOG.warn("[oalgomind] factory.verify failed", e);
            return JsonUtil.err("VERIFY_ERROR", e.getMessage());
        }
    }

    private VerifyPlan buildVerifyPlan(JsonObject params) throws IOException {
        if (params == null) {
            throw new IllegalArgumentException("Missing params");
        }
        String factoryName = JsonUtil.getString(params, "factory", "").trim();
        if (factoryName.isEmpty()) factoryName = JsonUtil.getString(params, "name", "").trim();
        String dimension = JsonUtil.getString(params, "dimension", "").trim();
        int waitTicks = Math.max(0, Math.min(MAX_WAIT_TICKS, JsonUtil.getInt(params, "waitTicks", DEFAULT_WAIT_TICKS)));
        boolean allowEquilibrated = JsonUtil.getBool(params, "allowEquilibrated", false);
        boolean includeSnapshots = JsonUtil.getBool(params, "includeSnapshots", false);

        int originX = 0;
        int originY = 0;
        int originZ = 0;
        boolean hasExplicitOrigin = false;
        JsonObject originObj = getObject(params, "origin");
        if (originObj != null) {
            originX = JsonUtil.getInt(originObj, "x", 0);
            originY = JsonUtil.getInt(originObj, "y", 0);
            originZ = JsonUtil.getInt(originObj, "z", 0);
            hasExplicitOrigin = true;
        } else if (params.has("originX") || params.has("originY") || params.has("originZ")) {
            originX = JsonUtil.getInt(params, "originX", 0);
            originY = JsonUtil.getInt(params, "originY", 0);
            originZ = JsonUtil.getInt(params, "originZ", 0);
            hasExplicitOrigin = true;
        }

        List<CheckItem> checks = new ArrayList<>();
        List<JsonObject> guiTargets = new ArrayList<>();

        if (!factoryName.isEmpty()) {
            ManifestBundle bundle = cachedManifest.get();
            if (bundle == null) {
                bundle = resolveAndLoadManifest(params);
            }
            FactoryEntry entry = bundle.findByName(factoryName);
            if (entry == null) {
                throw new IllegalArgumentException("Factory not found in manifest: " + factoryName);
            }
            if (!hasExplicitOrigin) {
                originX = entry.gridX;
                originY = entry.floorY;
                originZ = entry.gridZ;
            }
            for (JsonObject c : entry.checks) {
                checks.add(CheckItem.fromJson(c, originX, originY, originZ));
            }
            for (JsonObject g : entry.guiTargets) {
                guiTargets.add(g.deepCopy());
            }
        }

        // Explicit checks override/supply when provided
        if (params.has("checks") && params.get("checks").isJsonArray()) {
            checks.clear();
            for (JsonElement el : params.getAsJsonArray("checks")) {
                if (!el.isJsonObject()) continue;
                checks.add(CheckItem.fromJson(el.getAsJsonObject(), originX, originY, originZ));
            }
        }
        if (params.has("gui_targets") && params.get("gui_targets").isJsonArray()) {
            guiTargets.clear();
            for (JsonElement el : params.getAsJsonArray("gui_targets")) {
                if (el.isJsonObject()) guiTargets.add(el.getAsJsonObject().deepCopy());
            }
        }
        boolean verifyGui = JsonUtil.getBool(params, "verifyGui", !guiTargets.isEmpty());
        if (!verifyGui) {
            guiTargets.clear();
        }

        return new VerifyPlan(factoryName, dimension, originX, originY, originZ,
                waitTicks, allowEquilibrated, includeSnapshots, checks, guiTargets);
    }

    private List<JsonObject> captureAll(VerifyPlan plan) {
        int n = plan.checks.size();
        if (n == 0) {
            return Collections.emptyList();
        }
        if (n == 1) {
            CheckItem ci = plan.checks.get(0);
            return List.of(captureSnapshot(ci.worldX, ci.worldY, ci.worldZ, plan.dimension));
        }
        int[] xs = new int[n];
        int[] ys = new int[n];
        int[] zs = new int[n];
        for (int i = 0; i < n; i++) {
            CheckItem ci = plan.checks.get(i);
            xs[i] = ci.worldX;
            ys[i] = ci.worldY;
            zs[i] = ci.worldZ;
        }
        List<JsonObject> snaps = LiveWorldBridge.captureBatch(xs, ys, zs, plan.dimension);
        for (int i = 0; i < snaps.size(); i++) {
            JsonObject snapshot = snaps.get(i);
            if (!snapshot.has("nbt") || getObject(snapshot, "nbt") == null) {
                enrichFromRaycastRpc("raycast.block_entity", xs[i], ys[i], zs[i], plan.dimension, snapshot, true);
            }
            if (!snapshot.has("capabilities") || getObject(snapshot, "capabilities") == null) {
                enrichFromRaycastRpc("raycast.capabilities", xs[i], ys[i], zs[i], plan.dimension, snapshot, false);
            }
        }
        return snaps;
    }

    private int waitTicks(int targetTicks) throws InterruptedException {
        if (targetTicks <= 0) return 0;
        Integer startServerTick = LiveWorldBridge.getServerTickCount();
        long startWall = System.currentTimeMillis();
        long maxWaitMs = Math.max(10_000L, targetTicks * 150L);

        if (startServerTick != null) {
            int goal = startServerTick + targetTicks;
            while (System.currentTimeMillis() - startWall < maxWaitMs) {
                Integer cur = LiveWorldBridge.getServerTickCount();
                if (cur == null) break;
                if (cur >= goal) return cur - startServerTick;
                Thread.sleep(25L);
            }
            Integer end = LiveWorldBridge.getServerTickCount();
            return end != null ? Math.max(0, end - startServerTick) : 0;
        }

        Thread.sleep(targetTicks * 50L);
        return targetTicks;
    }

    private JsonObject buildVerifyReport(
            VerifyPlan plan, List<JsonObject> beforeSnaps, List<JsonObject> afterSnaps, int waitedTicks) {
        JsonArray checkResults = new JsonArray();
        int passedChecks = 0;
        int failedChecks = 0;

        for (int i = 0; i < plan.checks.size(); i++) {
            CheckItem ci = plan.checks.get(i);
            JsonObject before = i < beforeSnaps.size() ? beforeSnaps.get(i) : new JsonObject();
            JsonObject after = i < afterSnaps.size() ? afterSnaps.get(i) : new JsonObject();
            double eqMin = plan.allowEquilibrated ? ci.allowEquilibratedMin : 0.0;
            JsonObject verdict = evaluateProof(
                    ci.spec.proofType(), before, after,
                    ci.spec.nbtPath(), ci.spec.expectedItem(), ci.spec.direction(),
                    ci.blockstateCheck, eqMin
            );
            boolean ok = JsonUtil.getBool(verdict, "passed", false);
            if (ok) passedChecks++;
            else failedChecks++;

            JsonObject row = new JsonObject();
            row.addProperty("label", ci.spec.label());
            row.addProperty("x", ci.worldX);
            row.addProperty("y", ci.worldY);
            row.addProperty("z", ci.worldZ);
            row.addProperty("dx", ci.spec.dx());
            row.addProperty("dy", ci.spec.dy());
            row.addProperty("dz", ci.spec.dz());
            row.addProperty("proof_type", ci.spec.proofType());
            row.addProperty("note", ci.spec.note());
            row.addProperty("passed", ok);
            row.add("verdict", verdict);
            if (plan.includeSnapshots) {
                row.add("before", before);
                row.add("after", after);
            }
            checkResults.add(row);
        }

        JsonArray guiResults = new JsonArray();
        int guiPassed = 0;
        int guiFailed = 0;
        int guiSkipped = 0;
        for (JsonObject gt : plan.guiTargets) {
            JsonObject gr = verifyGuiTarget(plan, gt);
            guiResults.add(gr);
            if (JsonUtil.getBool(gr, "skipped", false)) guiSkipped++;
            else if (JsonUtil.getBool(gr, "passed", false)) guiPassed++;
            else guiFailed++;
        }

        int totalEval = passedChecks + failedChecks + guiPassed + guiFailed;
        boolean allPassed = totalEval > 0 && failedChecks == 0 && guiFailed == 0;
        String status = totalEval == 0 ? "NO_CHECKS" : (allPassed ? "PASS" : "FAIL");

        JsonObject out = JsonUtil.ok();
        out.addProperty("factory", plan.factoryName);
        out.addProperty("status", status);
        out.addProperty("passed", allPassed);
        out.addProperty("originX", plan.originX);
        out.addProperty("originY", plan.originY);
        out.addProperty("originZ", plan.originZ);
        out.addProperty("requestedWaitTicks", plan.waitTicks);
        out.addProperty("waitedTicks", waitedTicks);
        out.addProperty("passedChecks", passedChecks);
        out.addProperty("failedChecks", failedChecks);
        out.addProperty("totalChecks", plan.checks.size());
        out.addProperty("guiPassed", guiPassed);
        out.addProperty("guiFailed", guiFailed);
        out.addProperty("guiSkipped", guiSkipped);
        out.addProperty("guiTotal", plan.guiTargets.size());
        out.add("checks", checkResults);
        out.add("guiResults", guiResults);
        return out;
    }

    private JsonObject verifyGuiTarget(VerifyPlan plan, JsonObject target) {
        String label = JsonUtil.getString(target, "label", "");
        int dx = JsonUtil.getInt(target, "dx", 0);
        int dy = JsonUtil.getInt(target, "dy", 0);
        int dz = JsonUtil.getInt(target, "dz", 0);
        int wx = target.has("worldX") ? JsonUtil.getInt(target, "worldX", plan.originX + dx) : (plan.originX + dx);
        int wy = target.has("worldY") ? JsonUtil.getInt(target, "worldY", plan.originY + dy) : (plan.originY + dy);
        int wz = target.has("worldZ") ? JsonUtil.getInt(target, "worldZ", plan.originZ + dz) : (plan.originZ + dz);

        JsonObject row = new JsonObject();
        row.addProperty("label", label);
        row.addProperty("x", wx);
        row.addProperty("y", wy);
        row.addProperty("z", wz);

        if (JsonUtil.getBool(target, "no_gui_block", false)) {
            row.addProperty("skipped", true);
            row.addProperty("passed", false);
            row.addProperty("reason", "no_gui_block");
            return row;
        }

        List<String> expectedTokens = new ArrayList<>();
        if (target.has("expected_screen") && target.get("expected_screen").isJsonArray()) {
            for (JsonElement e : target.getAsJsonArray("expected_screen")) {
                String s = asString(e).trim();
                if (!s.isEmpty()) expectedTokens.add(s);
            }
        }
        row.add("expectedScreen", target.has("expected_screen") ? target.get("expected_screen").deepCopy() : new JsonArray());

        Optional<RpcHandler> interactOpt = context.getRpc("block.interact");
        if (interactOpt.isEmpty()) {
            row.addProperty("passed", false);
            row.addProperty("error", "block.interact RPC not registered");
            return row;
        }

        try {
            JsonObject req = new JsonObject();
            req.addProperty("x", wx);
            req.addProperty("y", wy);
            req.addProperty("z", wz);
            if (target.has("approach_faces")) {
                req.add("approach_faces", target.get("approach_faces").deepCopy());
            }
            if (target.has("assemble_clicks")) {
                req.addProperty("assemble_clicks", JsonUtil.getInt(target, "assemble_clicks", 0));
            }
            req.addProperty("waitTicks", 10);

            JsonObject interactResp = interactOpt.get().handle(req);
            row.add("interactResponse", interactResp != null ? interactResp : new JsonObject());

            String actualClass = interactResp != null ? JsonUtil.getString(interactResp, "screenClass", "") : "";
            String actualTitle = interactResp != null ? JsonUtil.getString(interactResp, "title", "") : "";
            String menuClass = "";

            Optional<RpcHandler> inspectOpt = context.getRpc("ui.inspect");
            if (inspectOpt.isPresent()) {
                JsonObject uiReq = new JsonObject();
                uiReq.addProperty("includeTooltips", false);
                JsonObject uiResp = inspectOpt.get().handle(uiReq);
                if (uiResp != null) {
                    if (actualClass.isEmpty()) actualClass = JsonUtil.getString(uiResp, "screenClass", "");
                    if (actualTitle.isEmpty()) actualTitle = JsonUtil.getString(uiResp, "title", "");
                    menuClass = JsonUtil.getString(uiResp, "menuClass", "");
                }
            }
            if (actualClass.isEmpty()) {
                JsonObject liveScreen = LiveWorldBridge.currentScreenInfo();
                actualClass = JsonUtil.getString(liveScreen, "screenClass", "");
                if (actualTitle.isEmpty()) actualTitle = JsonUtil.getString(liveScreen, "title", "");
            }

            row.addProperty("actualScreenClass", actualClass);
            row.addProperty("actualTitle", actualTitle);
            row.addProperty("menuClass", menuClass);

            boolean open = !actualClass.isEmpty();
            boolean matched = false;
            String matchedToken = "";
            if (open) {
                if (expectedTokens.isEmpty()) {
                    matched = true;
                } else {
                    String hay = (actualClass + " " + actualTitle + " " + menuClass).toLowerCase(Locale.ROOT);
                    for (String tok : expectedTokens) {
                        if (hay.contains(tok.toLowerCase(Locale.ROOT))) {
                            matched = true;
                            matchedToken = tok;
                            break;
                        }
                    }
                }
            }
            row.addProperty("screenOpen", open);
            row.addProperty("matchedToken", matchedToken);
            row.addProperty("passed", matched);
            row.addProperty("reason", matched
                    ? "Opened expected screen '" + actualClass + "' (matched '" + matchedToken + "')"
                    : (open ? "Opened unexpected screen '" + actualClass + "'" : "No screen opened"));
            return row;
        } catch (Exception e) {
            row.addProperty("passed", false);
            row.addProperty("error", e.getMessage() != null ? e.getMessage() : e.toString());
            return row;
        } finally {
            closeActiveScreen();
        }
    }

    private void closeActiveScreen() {
        Optional<RpcHandler> closeOpt = context.getRpc("ui.close");
        if (closeOpt.isPresent()) {
            try {
                closeOpt.get().handle(new JsonObject());
                return;
            } catch (Exception ignored) {
                // Fall back to LiveWorldBridge
            }
        }
        try {
            LiveWorldBridge.closeScreen();
        } catch (LinkageError | RuntimeException ignored) {
            // Safe ignore
        }
    }

    private Optional<?> resolveTaskManager() {
        try {
            Class<?> tmClass = Class.forName("com.oalgocraft.mind.core.TaskManager");
            return context.findService(tmClass);
        } catch (Throwable ignored) {
            return Optional.empty();
        }
    }

    private String submitToTaskManager(Object tm, MindTask task) throws Exception {
        var m = tm.getClass().getMethod("submit", MindTask.class);
        Object res = m.invoke(tm, task);
        return res != null ? res.toString() : task.id();
    }

    // -------------------------------------------------------------------------
    // Async tick-driven MindTask for factory.verify (async=true)
    // -------------------------------------------------------------------------

    private static final class FactoryVerifyTask implements MindTask {
        private final FactoryVerifier verifier;
        private final VerifyPlan plan;
        private final String id = "fverify-" + UUID.randomUUID().toString().substring(0, 8);
        private volatile Status status = Status.PENDING;
        private volatile double progress = 0.0;
        private volatile String error = "";
        private volatile JsonObject result = new JsonObject();
        private List<JsonObject> beforeSnaps;
        private int waitedTicks;
        private boolean cancelled;

        FactoryVerifyTask(FactoryVerifier verifier, VerifyPlan plan) {
            this.verifier = verifier;
            this.plan = plan;
        }

        @Override
        public String id() {
            return id;
        }

        @Override
        public String type() {
            return "factory_verify";
        }

        @Override
        public Status status() {
            return status;
        }

        @Override
        public double progress() {
            return progress;
        }

        @Override
        public void tick(Minecraft mc) {
            if (cancelled) {
                status = Status.CANCELLED;
                return;
            }
            try {
                if (status == Status.PENDING) {
                    status = Status.RUNNING;
                    beforeSnaps = verifier.captureAll(plan);
                    progress = plan.waitTicks == 0 ? 0.5 : 0.05;
                    if (plan.waitTicks > 0) return;
                }
                if (waitedTicks < plan.waitTicks) {
                    waitedTicks++;
                    progress = 0.05 + 0.85 * ((double) waitedTicks / Math.max(1, plan.waitTicks));
                    return;
                }
                List<JsonObject> afterSnaps = verifier.captureAll(plan);
                JsonObject report = verifier.buildVerifyReport(plan, beforeSnaps, afterSnaps, waitedTicks);
                result = report;
                progress = 1.0;
                status = Status.SUCCEEDED;
            } catch (Exception e) {
                error = e.getMessage() != null ? e.getMessage() : e.toString();
                LOG.warn("[oalgomind] async factory.verify task {} failed: {}", id, error, e);
                progress = 1.0;
                status = Status.FAILED;
            }
        }

        @Override
        public void cancel() {
            cancelled = true;
            if (!isDone()) {
                status = Status.CANCELLED;
            }
        }

        @Override
        public JsonObject resultJson() {
            return result;
        }

        @Override
        public String errorMessage() {
            return error;
        }
    }

    // -------------------------------------------------------------------------
    // Internal records
    // -------------------------------------------------------------------------

    private record BlockStateMatch(boolean matched, String reason) {
    }

    private record NamedDoublePair(String source, String key, Double before, Double after) {
    }

    private record ItemComparison(
            String source, ItemInventory before, ItemInventory after, boolean bothPresent, boolean afterPresent) {
    }

    private record FluidComparison(
            String source, FluidInventory before, FluidInventory after, boolean bothPresent, boolean afterPresent) {
    }

    private record ItemInventory(long total, Map<String, Long> counts) {
        static final ItemInventory EMPTY = new ItemInventory(0L, Map.of());

        long countMatching(String expected) {
            long sum = 0L;
            for (Map.Entry<String, Long> e : counts.entrySet()) {
                if (matchesResourceId(e.getKey(), expected)) {
                    sum += e.getValue();
                }
            }
            return sum;
        }

        List<String> increasedFrom(ItemInventory before) {
            List<String> out = null;
            for (Map.Entry<String, Long> e : counts.entrySet()) {
                long prev = before.counts.getOrDefault(e.getKey(), 0L);
                if (e.getValue() > prev) {
                    if (out == null) out = new ArrayList<>(4);
                    out.add(e.getKey() + ":" + prev + "->" + e.getValue());
                }
            }
            return out != null ? out : Collections.emptyList();
        }
    }

    private record FluidInventory(long totalMb, Map<String, Long> amounts) {
        static final FluidInventory EMPTY = new FluidInventory(0L, Map.of());

        long amountMatching(String expected) {
            long sum = 0L;
            for (Map.Entry<String, Long> e : amounts.entrySet()) {
                if (matchesResourceId(e.getKey(), expected)) {
                    sum += e.getValue();
                }
            }
            return sum;
        }

        List<String> increasedFrom(FluidInventory before) {
            List<String> out = null;
            for (Map.Entry<String, Long> e : amounts.entrySet()) {
                long prev = before.amounts.getOrDefault(e.getKey(), 0L);
                if (e.getValue() > prev) {
                    if (out == null) out = new ArrayList<>(4);
                    out.add(e.getKey() + ":" + prev + "->" + e.getValue());
                }
            }
            return out != null ? out : Collections.emptyList();
        }
    }

    private record ManifestSource(int defaultPart, String origin, JsonObject json) {
    }

    private record FactoryEntry(
            String name,
            int part,
            String district,
            String mod,
            int floorY,
            int gridX,
            int gridZ,
            JsonArray size,
            JsonArray postPlaceCmds,
            JsonArray postPlaceRightClicks,
            List<JsonObject> checks,
            List<JsonObject> guiTargets
    ) {
        JsonObject toJson(boolean includeChecks) {
            JsonObject o = new JsonObject();
            o.addProperty("name", name);
            o.addProperty("part", part);
            o.addProperty("district", district);
            o.addProperty("mod", mod);
            o.addProperty("floorY", floorY);
            o.addProperty("gridX", gridX);
            o.addProperty("gridZ", gridZ);
            JsonObject origin = new JsonObject();
            origin.addProperty("x", gridX);
            origin.addProperty("y", floorY);
            origin.addProperty("z", gridZ);
            o.add("worldOrigin", origin);
            o.add("size", size.deepCopy());
            o.addProperty("checkCount", checks.size());
            o.addProperty("guiTargetCount", guiTargets.size());
            if (includeChecks) {
                o.add("postPlaceCmds", postPlaceCmds.deepCopy());
                o.add("postPlaceRightClicks", postPlaceRightClicks.deepCopy());
                JsonArray cArr = new JsonArray();
                for (JsonObject c : checks) cArr.add(c.deepCopy());
                o.add("checks", cArr);
                JsonArray gArr = new JsonArray();
                for (JsonObject g : guiTargets) gArr.add(g.deepCopy());
                o.add("guiTargets", gArr);
            }
            return o;
        }
    }

    private record ManifestBundle(
            List<FactoryEntry> entries,
            List<String> sources,
            int part1Count,
            int part2Count,
            int totalChecks,
            int totalGuiTargets,
            Map<String, Integer> proofTypeCounts,
            Map<String, FactoryEntry> byLowerName
    ) {
        ManifestBundle(
                List<FactoryEntry> entries,
                List<String> sources,
                int part1Count,
                int part2Count,
                int totalChecks,
                int totalGuiTargets,
                Map<String, Integer> proofTypeCounts
        ) {
            this(entries, sources, part1Count, part2Count, totalChecks, totalGuiTargets,
                    proofTypeCounts, indexByLowerName(entries));
        }

        private static Map<String, FactoryEntry> indexByLowerName(List<FactoryEntry> entries) {
            Map<String, FactoryEntry> idx = HashMap.newHashMap(entries.size());
            for (FactoryEntry e : entries) {
                idx.putIfAbsent(normLower(e.name), e);
            }
            return idx;
        }

        FactoryEntry findByName(String name) {
            if (name == null) return null;
            FactoryEntry hit = byLowerName.get(normLower(name));
            if (hit != null) return hit;
            // Fallback for any non-trimmed caller name (preserving exact equalsIgnoreCase semantics).
            for (FactoryEntry e : entries) {
                if (e.name.equalsIgnoreCase(name)) return e;
            }
            return null;
        }

        JsonObject toJson(String factoryFilter, String districtFilter, boolean includeChecks) {
            JsonArray arr = new JsonArray();
            String ff = factoryFilter != null ? factoryFilter.trim() : "";
            String df = districtFilter != null ? districtFilter.trim() : "";
            for (FactoryEntry e : entries) {
                if (!ff.isEmpty() && !e.name.equalsIgnoreCase(ff)) continue;
                if (!df.isEmpty() && !e.district.equalsIgnoreCase(df)) continue;
                arr.add(e.toJson(includeChecks));
            }
            JsonArray srcArr = new JsonArray();
            for (String s : sources) srcArr.add(s);
            JsonObject pCounts = new JsonObject();
            for (Map.Entry<String, Integer> pe : proofTypeCounts.entrySet()) {
                pCounts.addProperty(pe.getKey(), pe.getValue());
            }
            JsonObject out = JsonUtil.ok();
            out.addProperty("count", arr.size());
            out.addProperty("totalFactories", entries.size());
            out.addProperty("part1Count", part1Count);
            out.addProperty("part2Count", part2Count);
            out.addProperty("totalChecks", totalChecks);
            out.addProperty("totalGuiTargets", totalGuiTargets);
            out.add("proofTypeCounts", pCounts);
            out.add("sources", srcArr);
            out.add("factories", arr);
            return out;
        }
    }

    private record CheckItem(
            FactoryCheckSpec spec,
            int worldX,
            int worldY,
            int worldZ,
            String blockstateCheck,
            double allowEquilibratedMin
    ) {
        static CheckItem fromJson(JsonObject o, int originX, int originY, int originZ) {
            FactoryCheckSpec spec = FactoryCheckSpec.fromJson(o);
            int wx = o.has("worldX") ? JsonUtil.getInt(o, "worldX", originX + spec.dx())
                    : (o.has("x") ? JsonUtil.getInt(o, "x", originX + spec.dx()) : (originX + spec.dx()));
            int wy = o.has("worldY") ? JsonUtil.getInt(o, "worldY", originY + spec.dy())
                    : (o.has("y") ? JsonUtil.getInt(o, "y", originY + spec.dy()) : (originY + spec.dy()));
            int wz = o.has("worldZ") ? JsonUtil.getInt(o, "worldZ", originZ + spec.dz())
                    : (o.has("z") ? JsonUtil.getInt(o, "z", originZ + spec.dz()) : (originZ + spec.dz()));
            String bs = JsonUtil.getString(o, "blockstate_check", "");
            double eq = JsonUtil.getDouble(o, "allow_equilibrated_min", 0.0);
            return new CheckItem(spec, wx, wy, wz, bs, eq);
        }
    }

    private record VerifyPlan(
            String factoryName,
            String dimension,
            int originX,
            int originY,
            int originZ,
            int waitTicks,
            boolean allowEquilibrated,
            boolean includeSnapshots,
            List<CheckItem> checks,
            List<JsonObject> guiTargets
    ) {
    }

    // -------------------------------------------------------------------------
    // Compact palette-indexed schematic grid & structural placement verifier (pure Java)
    // -------------------------------------------------------------------------

    /**
     * Pure-Java world/reference blockstate sampler used by {@link #verifySchematicPlacement} and
     * {@link #verifyGridPlacement} without requiring Minecraft classloading or {@code BlockPos} boxing.
     */
    @FunctionalInterface
    public interface BlockStateSampler {
        String blockStateAt(int worldX, int worldY, int worldZ);
    }

    /** Single block mismatch discovered during structural schematic verification. */
    public record SchematicMismatch(int x, int y, int z, String expected, String actual) {
    }

    /** Summary result of verifying a placed schematic against actual block states. */
    public record SchematicVerificationResult(
            int totalExpected,
            int matched,
            int missing,
            int mismatched,
            List<SchematicMismatch> sampleMismatches
    ) {
        public boolean passed() {
            return totalExpected > 0 && missing == 0 && mismatched == 0;
        }

        public double matchRatio() {
            return totalExpected > 0 ? (double) matched / totalExpected : 1.0;
        }

        public JsonObject toJson() {
            JsonObject o = new JsonObject();
            o.addProperty("passed", passed());
            o.addProperty("totalExpected", totalExpected);
            o.addProperty("matched", matched);
            o.addProperty("missing", missing);
            o.addProperty("mismatched", mismatched);
            o.addProperty("matchRatio", matchRatio());
            JsonArray samples = new JsonArray();
            for (SchematicMismatch m : sampleMismatches) {
                JsonObject mo = new JsonObject();
                mo.addProperty("x", m.x());
                mo.addProperty("y", m.y());
                mo.addProperty("z", m.z());
                mo.addProperty("expected", m.expected());
                mo.addProperty("actual", m.actual());
                samples.add(mo);
            }
            o.add("sampleMismatches", samples);
            return o;
        }
    }

    /**
     * Compact palette-indexed 3D voxel lookup structure backed by flat primitive arrays
     * ({@code byte[]} for &le;127 palette entries, {@code short[]} for &le;32,767, {@code int[]} above,
     * or a zero-boxing open-addressed primitive coordinate table when sparse/out-of-bounds).
     * Replaces boxed {@code HashMap<BlockPos, String>} during large schematic inspection and verification.
     */
    public static final class CompactSchematicGrid {
        private static final int DENSE_VOLUME_LIMIT = 16_777_216;

        private final int sizeX;
        private final int sizeY;
        private final int sizeZ;
        private final String[] paletteStates;
        private final String[] paletteBaseIds;
        private final boolean[] paletteIsAir;
        private final int nonAirCount;

        private final byte[] byteCells;
        private final short[] shortCells;
        private final int[] intCells;
        private final PrimitiveCoordTable sparseCells;

        private CompactSchematicGrid(
                int sizeX,
                int sizeY,
                int sizeZ,
                String[] paletteStates,
                String[] paletteBaseIds,
                boolean[] paletteIsAir,
                int nonAirCount,
                byte[] byteCells,
                short[] shortCells,
                int[] intCells,
                PrimitiveCoordTable sparseCells
        ) {
            this.sizeX = sizeX;
            this.sizeY = sizeY;
            this.sizeZ = sizeZ;
            this.paletteStates = paletteStates;
            this.paletteBaseIds = paletteBaseIds;
            this.paletteIsAir = paletteIsAir;
            this.nonAirCount = nonAirCount;
            this.byteCells = byteCells;
            this.shortCells = shortCells;
            this.intCells = intCells;
            this.sparseCells = sparseCells;
        }

        public static CompactSchematicGrid fromSpec(SchematicSpec spec) {
            if (spec == null) {
                return new CompactSchematicGrid(0, 0, 0, new String[0], new String[0], new boolean[0],
                        0, null, null, null, null);
            }
            List<String> palList = spec.palette() != null ? spec.palette() : Collections.emptyList();
            int palSize = palList.size();
            String[] states = new String[palSize];
            String[] baseIds = new String[palSize];
            boolean[] isAir = new boolean[palSize];
            for (int i = 0; i < palSize; i++) {
                String s = palList.get(i);
                states[i] = s != null ? s : "minecraft:air";
                String base = SchematicData.stripProperties(states[i]);
                baseIds[i] = base;
                isAir[i] = base.isEmpty() || AIR_IDS.contains(normLower(base))
                        || "minecraft:structure_void".equals(base);
            }

            List<BlockEntry> blocks = spec.blocks();
            int blockCount = blocks != null ? blocks.size() : 0;
            int sx = Math.max(0, spec.sizeX());
            int sy = Math.max(0, spec.sizeY());
            int sz = Math.max(0, spec.sizeZ());
            long volLong = (long) sx * sy * sz;

            boolean canUseDense = sx > 0 && sy > 0 && sz > 0 && volLong <= DENSE_VOLUME_LIMIT;
            if (canUseDense && blockCount > 0) {
                // Verify all non-air blocks lie inside [0..sx) x [0..sy) x [0..sz).
                if (blocks instanceof CompactBlockList compact) {
                    for (int i = 0; i < blockCount; i++) {
                        int p = compact.paletteIndexAt(i);
                        if (p < 0 || p >= palSize || isAir[p]) continue;
                        int x = compact.xAt(i);
                        int y = compact.yAt(i);
                        int z = compact.zAt(i);
                        if (x < 0 || x >= sx || y < 0 || y >= sy || z < 0 || z >= sz) {
                            canUseDense = false;
                            break;
                        }
                    }
                } else {
                    for (int i = 0; i < blockCount; i++) {
                        BlockEntry b = blocks.get(i);
                        if (b == null) continue;
                        int p = b.paletteIndex();
                        if (p < 0 || p >= palSize || isAir[p]) continue;
                        if (b.x() < 0 || b.x() >= sx || b.y() < 0 || b.y() >= sy || b.z() < 0 || b.z() >= sz) {
                            canUseDense = false;
                            break;
                        }
                    }
                }
            }

            if (canUseDense) {
                int vol = (int) volLong;
                int nonAir = 0;
                if (palSize <= Byte.MAX_VALUE) {
                    byte[] cells = new byte[vol];
                    Arrays.fill(cells, (byte) -1);
                    if (blocks instanceof CompactBlockList compact) {
                        for (int i = 0; i < blockCount; i++) {
                            int p = compact.paletteIndexAt(i);
                            if (p < 0 || p >= palSize || isAir[p]) continue;
                            int idx = (compact.yAt(i) * sz + compact.zAt(i)) * sx + compact.xAt(i);
                            if (cells[idx] < 0) nonAir++;
                            cells[idx] = (byte) p;
                        }
                    } else if (blocks != null) {
                        for (int i = 0; i < blockCount; i++) {
                            BlockEntry b = blocks.get(i);
                            if (b == null) continue;
                            int p = b.paletteIndex();
                            if (p < 0 || p >= palSize || isAir[p]) continue;
                            int idx = (b.y() * sz + b.z()) * sx + b.x();
                            if (cells[idx] < 0) nonAir++;
                            cells[idx] = (byte) p;
                        }
                    }
                    return new CompactSchematicGrid(sx, sy, sz, states, baseIds, isAir, nonAir,
                            cells, null, null, null);
                }
                if (palSize <= Short.MAX_VALUE) {
                    short[] cells = new short[vol];
                    Arrays.fill(cells, (short) -1);
                    if (blocks instanceof CompactBlockList compact) {
                        for (int i = 0; i < blockCount; i++) {
                            int p = compact.paletteIndexAt(i);
                            if (p < 0 || p >= palSize || isAir[p]) continue;
                            int idx = (compact.yAt(i) * sz + compact.zAt(i)) * sx + compact.xAt(i);
                            if (cells[idx] < 0) nonAir++;
                            cells[idx] = (short) p;
                        }
                    } else if (blocks != null) {
                        for (int i = 0; i < blockCount; i++) {
                            BlockEntry b = blocks.get(i);
                            if (b == null) continue;
                            int p = b.paletteIndex();
                            if (p < 0 || p >= palSize || isAir[p]) continue;
                            int idx = (b.y() * sz + b.z()) * sx + b.x();
                            if (cells[idx] < 0) nonAir++;
                            cells[idx] = (short) p;
                        }
                    }
                    return new CompactSchematicGrid(sx, sy, sz, states, baseIds, isAir, nonAir,
                            null, cells, null, null);
                }
                int[] cells = new int[vol];
                Arrays.fill(cells, -1);
                if (blocks instanceof CompactBlockList compact) {
                    for (int i = 0; i < blockCount; i++) {
                        int p = compact.paletteIndexAt(i);
                        if (p < 0 || p >= palSize || isAir[p]) continue;
                        int idx = (compact.yAt(i) * sz + compact.zAt(i)) * sx + compact.xAt(i);
                        if (cells[idx] < 0) nonAir++;
                        cells[idx] = p;
                    }
                } else if (blocks != null) {
                    for (int i = 0; i < blockCount; i++) {
                        BlockEntry b = blocks.get(i);
                        if (b == null) continue;
                        int p = b.paletteIndex();
                        if (p < 0 || p >= palSize || isAir[p]) continue;
                        int idx = (b.y() * sz + b.z()) * sx + b.x();
                        if (cells[idx] < 0) nonAir++;
                        cells[idx] = p;
                    }
                }
                return new CompactSchematicGrid(sx, sy, sz, states, baseIds, isAir, nonAir,
                        null, null, cells, null);
            }

            // Sparse zero-boxing primitive open-addressed coordinate table fallback.
            PrimitiveCoordTable sparse = new PrimitiveCoordTable(Math.max(16, blockCount));
            if (blocks instanceof CompactBlockList compact) {
                for (int i = 0; i < blockCount; i++) {
                    int p = compact.paletteIndexAt(i);
                    if (p < 0 || p >= palSize || isAir[p]) continue;
                    sparse.put(compact.xAt(i), compact.yAt(i), compact.zAt(i), p);
                }
            } else if (blocks != null) {
                for (int i = 0; i < blockCount; i++) {
                    BlockEntry b = blocks.get(i);
                    if (b == null) continue;
                    int p = b.paletteIndex();
                    if (p < 0 || p >= palSize || isAir[p]) continue;
                    sparse.put(b.x(), b.y(), b.z(), p);
                }
            }
            return new CompactSchematicGrid(sx, sy, sz, states, baseIds, isAir, sparse.size(),
                    null, null, null, sparse);
        }

        public int sizeX() { return sizeX; }
        public int sizeY() { return sizeY; }
        public int sizeZ() { return sizeZ; }
        public int paletteSize() { return paletteStates.length; }
        public int nonAirCount() { return nonAirCount; }
        public boolean isDense() { return sparseCells == null && (byteCells != null || shortCells != null || intCells != null); }

        public int storageBytesPerVoxel() {
            if (byteCells != null) return 1;
            if (shortCells != null) return 2;
            if (intCells != null) return 4;
            return 0;
        }

        public long estimatedMemoryBytes() {
            if (byteCells != null) return byteCells.length;
            if (shortCells != null) return (long) shortCells.length * 2L;
            if (intCells != null) return (long) intCells.length * 4L;
            if (sparseCells != null) return sparseCells.estimatedMemoryBytes();
            return 0L;
        }

        public int paletteIndexAt(int x, int y, int z) {
            if (sparseCells != null) {
                return sparseCells.getOrDefault(x, y, z, -1);
            }
            if (x < 0 || x >= sizeX || y < 0 || y >= sizeY || z < 0 || z >= sizeZ) {
                return -1;
            }
            int idx = (y * sizeZ + z) * sizeX + x;
            if (byteCells != null) return byteCells[idx];
            if (shortCells != null) return shortCells[idx];
            if (intCells != null) return intCells[idx];
            return -1;
        }

        public String blockStateAt(int x, int y, int z) {
            int p = paletteIndexAt(x, y, z);
            return p >= 0 ? paletteStates[p] : "minecraft:air";
        }

        public String baseBlockIdAt(int x, int y, int z) {
            int p = paletteIndexAt(x, y, z);
            return p >= 0 ? paletteBaseIds[p] : "minecraft:air";
        }

        public int[] computePaletteCounts() {
            int[] counts = new int[paletteStates.length];
            if (byteCells != null) {
                for (byte v : byteCells) {
                    if (v >= 0) counts[v]++;
                }
            } else if (shortCells != null) {
                for (short v : shortCells) {
                    if (v >= 0) counts[v]++;
                }
            } else if (intCells != null) {
                for (int v : intCells) {
                    if (v >= 0) counts[v]++;
                }
            } else if (sparseCells != null) {
                sparseCells.accumulateCounts(counts);
            }
            return counts;
        }
    }

    /** Zero-boxing open-addressed primitive {@code (x, y, z) -> paletteIndex} hash table. */
    private static final class PrimitiveCoordTable {
        private int[] xs;
        private int[] ys;
        private int[] zs;
        private int[] valsPlusOne; // 0 = empty slot, else paletteIndex + 1
        private int mask;
        private int size;
        private int threshold;

        PrimitiveCoordTable(int expected) {
            int cap = 16;
            int target = Math.max(16, (int) ((expected / 0.65f) + 1));
            while (cap < target && cap < (1 << 28)) {
                cap <<= 1;
            }
            this.xs = new int[cap];
            this.ys = new int[cap];
            this.zs = new int[cap];
            this.valsPlusOne = new int[cap];
            this.mask = cap - 1;
            this.threshold = (int) (cap * 0.65f);
        }

        int size() {
            return size;
        }

        long estimatedMemoryBytes() {
            return (long) xs.length * 16L;
        }

        void put(int x, int y, int z, int paletteIndex) {
            if (size >= threshold) {
                rehash();
            }
            int slot = hashCoord(x, y, z) & mask;
            while (true) {
                int v = valsPlusOne[slot];
                if (v == 0) {
                    xs[slot] = x;
                    ys[slot] = y;
                    zs[slot] = z;
                    valsPlusOne[slot] = paletteIndex + 1;
                    size++;
                    return;
                }
                if (xs[slot] == x && ys[slot] == y && zs[slot] == z) {
                    valsPlusOne[slot] = paletteIndex + 1;
                    return;
                }
                slot = (slot + 1) & mask;
            }
        }

        int getOrDefault(int x, int y, int z, int fallback) {
            if (size == 0) return fallback;
            int slot = hashCoord(x, y, z) & mask;
            while (true) {
                int v = valsPlusOne[slot];
                if (v == 0) return fallback;
                if (xs[slot] == x && ys[slot] == y && zs[slot] == z) {
                    return v - 1;
                }
                slot = (slot + 1) & mask;
            }
        }

        void accumulateCounts(int[] counts) {
            int[] v = valsPlusOne;
            for (int i = 0; i < v.length; i++) {
                int p1 = v[i];
                if (p1 > 0) {
                    counts[p1 - 1]++;
                }
            }
        }

        private void rehash() {
            int[] ox = xs, oy = ys, oz = zs, ov = valsPlusOne;
            int newCap = ox.length << 1;
            int[] nx = new int[newCap];
            int[] ny = new int[newCap];
            int[] nz = new int[newCap];
            int[] nv = new int[newCap];
            int nMask = newCap - 1;
            for (int i = 0; i < ox.length; i++) {
                int v = ov[i];
                if (v != 0) {
                    int slot = hashCoord(ox[i], oy[i], oz[i]) & nMask;
                    while (nv[slot] != 0) {
                        slot = (slot + 1) & nMask;
                    }
                    nx[slot] = ox[i];
                    ny[slot] = oy[i];
                    nz[slot] = oz[i];
                    nv[slot] = v;
                }
            }
            xs = nx;
            ys = ny;
            zs = nz;
            valsPlusOne = nv;
            mask = nMask;
            threshold = (int) (newCap * 0.65f);
        }

        private static int hashCoord(int x, int y, int z) {
            int h = x * 0x9E3779B9 ^ y * 0x85EBCA6B ^ z * 0xC2B2AE35;
            h ^= (h >>> 16);
            return h;
        }
    }

    /** Builds a compact palette-indexed primitive 3D grid from a parsed {@link SchematicSpec}. */
    public static CompactSchematicGrid buildCompactGrid(SchematicSpec spec) {
        return CompactSchematicGrid.fromSpec(spec);
    }

    /**
     * Verifies every non-air block of a {@link SchematicSpec} against {@code sampler} using direct
     * primitive-array iteration (zero {@code BlockPos} or {@code HashMap} allocations).
     */
    public static SchematicVerificationResult verifySchematicPlacement(
            SchematicSpec spec,
            int originX,
            int originY,
            int originZ,
            BlockStateSampler sampler,
            boolean matchProperties,
            int maxMismatchSamples
    ) {
        if (spec == null || spec.palette() == null || spec.blocks() == null || sampler == null) {
            return new SchematicVerificationResult(0, 0, 0, 0, Collections.emptyList());
        }
        List<String> palList = spec.palette();
        int palSize = palList.size();
        String[] palStates = new String[palSize];
        String[] palBaseIds = new String[palSize];
        boolean[] palIsAir = new boolean[palSize];
        for (int i = 0; i < palSize; i++) {
            String s = palList.get(i);
            palStates[i] = s != null ? s : "minecraft:air";
            String base = SchematicData.stripProperties(palStates[i]);
            palBaseIds[i] = base;
            palIsAir[i] = base.isEmpty() || AIR_IDS.contains(normLower(base))
                    || "minecraft:structure_void".equals(base);
        }

        int total = 0;
        int matched = 0;
        int missing = 0;
        int mismatched = 0;
        int cap = Math.max(0, maxMismatchSamples);
        List<SchematicMismatch> samples = cap > 0 ? new ArrayList<>(Math.min(cap, 32)) : Collections.emptyList();

        List<BlockEntry> blocks = spec.blocks();
        int n = blocks.size();
        if (blocks instanceof CompactBlockList compact) {
            for (int i = 0; i < n; i++) {
                int p = compact.paletteIndexAt(i);
                if (p < 0 || p >= palSize || palIsAir[p]) continue;
                int x = compact.xAt(i);
                int y = compact.yAt(i);
                int z = compact.zAt(i);
                total++;
                String actual = sampler.blockStateAt(originX + x, originY + y, originZ + z);
                if (actual == null || isAirStateFast(actual)) {
                    missing++;
                    if (samples.size() < cap) {
                        samples.add(new SchematicMismatch(x, y, z,
                                matchProperties ? palStates[p] : palBaseIds[p],
                                actual != null ? actual : "minecraft:air"));
                    }
                } else if (matchesExpectedBlockState(actual, palStates[p], palBaseIds[p], matchProperties)) {
                    matched++;
                } else {
                    mismatched++;
                    if (samples.size() < cap) {
                        samples.add(new SchematicMismatch(x, y, z,
                                matchProperties ? palStates[p] : palBaseIds[p], actual));
                    }
                }
            }
        } else {
            for (int i = 0; i < n; i++) {
                BlockEntry b = blocks.get(i);
                if (b == null) continue;
                int p = b.paletteIndex();
                if (p < 0 || p >= palSize || palIsAir[p]) continue;
                int x = b.x();
                int y = b.y();
                int z = b.z();
                total++;
                String actual = sampler.blockStateAt(originX + x, originY + y, originZ + z);
                if (actual == null || isAirStateFast(actual)) {
                    missing++;
                    if (samples.size() < cap) {
                        samples.add(new SchematicMismatch(x, y, z,
                                matchProperties ? palStates[p] : palBaseIds[p],
                                actual != null ? actual : "minecraft:air"));
                    }
                } else if (matchesExpectedBlockState(actual, palStates[p], palBaseIds[p], matchProperties)) {
                    matched++;
                } else {
                    mismatched++;
                    if (samples.size() < cap) {
                        samples.add(new SchematicMismatch(x, y, z,
                                matchProperties ? palStates[p] : palBaseIds[p], actual));
                    }
                }
            }
        }

        return new SchematicVerificationResult(total, matched, missing, mismatched,
                samples.isEmpty() ? Collections.emptyList() : Collections.unmodifiableList(samples));
    }

    /**
     * Verifies a pre-built {@link CompactSchematicGrid} directly over its flat primitive arrays
     * in cache-friendly {@code (y, z, x)} order with zero per-block heap allocations.
     */
    public static SchematicVerificationResult verifyGridPlacement(
            CompactSchematicGrid grid,
            int originX,
            int originY,
            int originZ,
            BlockStateSampler sampler,
            boolean matchProperties,
            int maxMismatchSamples
    ) {
        if (grid == null || sampler == null || grid.nonAirCount == 0) {
            return new SchematicVerificationResult(0, 0, 0, 0, Collections.emptyList());
        }
        String[] palStates = grid.paletteStates;
        String[] palBaseIds = grid.paletteBaseIds;
        int total = 0;
        int matched = 0;
        int missing = 0;
        int mismatched = 0;
        int cap = Math.max(0, maxMismatchSamples);
        List<SchematicMismatch> samples = cap > 0 ? new ArrayList<>(Math.min(cap, 32)) : Collections.emptyList();

        if (grid.sparseCells != null) {
            PrimitiveCoordTable t = grid.sparseCells;
            int[] xs = t.xs, ys = t.ys, zs = t.zs, vp1 = t.valsPlusOne;
            for (int i = 0; i < vp1.length; i++) {
                int p1 = vp1[i];
                if (p1 <= 0) continue;
                int p = p1 - 1;
                int x = xs[i], y = ys[i], z = zs[i];
                total++;
                String actual = sampler.blockStateAt(originX + x, originY + y, originZ + z);
                if (actual == null || isAirStateFast(actual)) {
                    missing++;
                    if (samples.size() < cap) {
                        samples.add(new SchematicMismatch(x, y, z,
                                matchProperties ? palStates[p] : palBaseIds[p],
                                actual != null ? actual : "minecraft:air"));
                    }
                } else if (matchesExpectedBlockState(actual, palStates[p], palBaseIds[p], matchProperties)) {
                    matched++;
                } else {
                    mismatched++;
                    if (samples.size() < cap) {
                        samples.add(new SchematicMismatch(x, y, z,
                                matchProperties ? palStates[p] : palBaseIds[p], actual));
                    }
                }
            }
        } else {
            int sx = grid.sizeX;
            int sy = grid.sizeY;
            int sz = grid.sizeZ;
            byte[] bCells = grid.byteCells;
            short[] sCells = grid.shortCells;
            int[] iCells = grid.intCells;
            int idx = 0;
            for (int y = 0; y < sy; y++) {
                int wy = originY + y;
                for (int z = 0; z < sz; z++) {
                    int wz = originZ + z;
                    for (int x = 0; x < sx; x++, idx++) {
                        int p = bCells != null ? bCells[idx]
                                : (sCells != null ? sCells[idx] : iCells[idx]);
                        if (p < 0) continue;
                        total++;
                        String actual = sampler.blockStateAt(originX + x, wy, wz);
                        if (actual == null || isAirStateFast(actual)) {
                            missing++;
                            if (samples.size() < cap) {
                                samples.add(new SchematicMismatch(x, y, z,
                                        matchProperties ? palStates[p] : palBaseIds[p],
                                        actual != null ? actual : "minecraft:air"));
                            }
                        } else if (matchesExpectedBlockState(actual, palStates[p], palBaseIds[p], matchProperties)) {
                            matched++;
                        } else {
                            mismatched++;
                            if (samples.size() < cap) {
                                samples.add(new SchematicMismatch(x, y, z,
                                        matchProperties ? palStates[p] : palBaseIds[p], actual));
                            }
                        }
                    }
                }
            }
        }
        return new SchematicVerificationResult(total, matched, missing, mismatched,
                samples.isEmpty() ? Collections.emptyList() : Collections.unmodifiableList(samples));
    }

    private static boolean isAirStateFast(String state) {
        int len = state.length();
        int br = state.indexOf('[');
        int end = br >= 0 ? br : len;
        int start = 0;
        while (start < end && state.charAt(start) <= ' ') start++;
        while (end > start && state.charAt(end - 1) <= ' ') end--;
        int idLen = end - start;
        if (idLen == 0) return true;
        // Fast length-filtered ASCII checks against air/cave_air/void_air/structure_void.
        return switch (idLen) {
            case 3 -> equalsIgnoreCaseAsciiRange(state, start, "air", 0, 3);
            case 13 -> equalsIgnoreCaseAsciiRange(state, start, "minecraft:air", 0, 13);
            case 18 -> equalsIgnoreCaseAsciiRange(state, start, "minecraft:cave_air", 0, 18)
                    || equalsIgnoreCaseAsciiRange(state, start, "minecraft:void_air", 0, 18);
            case 24 -> equalsIgnoreCaseAsciiRange(state, start, "minecraft:structure_void", 0, 24);
            default -> false;
        };
    }

    private static boolean matchesExpectedBlockState(
            String actual, String expectedState, String expectedBaseId, boolean matchProperties) {
        if (matchProperties) {
            if (actual.equals(expectedState)) return true;
            return actual.length() == expectedState.length()
                    && equalsIgnoreCaseAsciiRange(actual, 0, expectedState, 0, actual.length());
        }
        int br = actual.indexOf('[');
        int end = br >= 0 ? br : actual.length();
        int start = 0;
        while (start < end && actual.charAt(start) <= ' ') start++;
        while (end > start && actual.charAt(end - 1) <= ' ') end--;
        int len = end - start;
        if (len != expectedBaseId.length()) {
            return false;
        }
        return equalsIgnoreCaseAsciiRange(actual, start, expectedBaseId, 0, len);
    }

    // -------------------------------------------------------------------------
    // Isolated MC 26.4 / NeoForge 26.4 Transfer API runtime bridge
    // -------------------------------------------------------------------------

    private static final class LiveWorldBridge {
        private static final Direction[] SNAPSHOT_DIRS = buildSnapshotDirs();

        private static Direction[] buildSnapshotDirs() {
            Direction[] vals = Direction.values();
            Direction[] out = new Direction[vals.length + 1];
            out[0] = null;
            System.arraycopy(vals, 0, out, 1, vals.length);
            return out;
        }

        private static final ClassValue<ZeroCoreReflectCache> ZEROCORE_CACHE = new ClassValue<>() {
            @Override
            protected ZeroCoreReflectCache computeValue(Class<?> type) {
                return ZeroCoreReflectCache.inspect(type);
            }
        };

        private static final class ZeroCoreReflectCache {
            final Method isMachineAssembled;
            final Method isConnected;
            final Method isMultiblockSaveDelegate;
            final Method getMultiblockController;
            final Method isAssembled;
            final Method isAssembledAndActive;
            final Method isMachineActive;
            final Method getFuelAmount;
            final Method getWasteAmount;
            final Method getFuelHeatValue;
            final Method getReactorHeatValue;
            final Method getRotorSpeed;
            final Method isInductorEngaged;
            final Method getEnergyGeneratedLastTick;
            final Method getRotorEfficiencyLastTick;
            final Method getEnergyStored;
            final Object forgeEnergyEnumArg;

            private ZeroCoreReflectCache(
                    Method isMachineAssembled, Method isConnected, Method isMultiblockSaveDelegate,
                    Method getMultiblockController, Method isAssembled, Method isAssembledAndActive,
                    Method isMachineActive, Method getFuelAmount, Method getWasteAmount,
                    Method getFuelHeatValue, Method getReactorHeatValue, Method getRotorSpeed,
                    Method isInductorEngaged, Method getEnergyGeneratedLastTick,
                    Method getRotorEfficiencyLastTick, Method getEnergyStored, Object forgeEnergyEnumArg) {
                this.isMachineAssembled = isMachineAssembled;
                this.isConnected = isConnected;
                this.isMultiblockSaveDelegate = isMultiblockSaveDelegate;
                this.getMultiblockController = getMultiblockController;
                this.isAssembled = isAssembled;
                this.isAssembledAndActive = isAssembledAndActive;
                this.isMachineActive = isMachineActive;
                this.getFuelAmount = getFuelAmount;
                this.getWasteAmount = getWasteAmount;
                this.getFuelHeatValue = getFuelHeatValue;
                this.getReactorHeatValue = getReactorHeatValue;
                this.getRotorSpeed = getRotorSpeed;
                this.isInductorEngaged = isInductorEngaged;
                this.getEnergyGeneratedLastTick = getEnergyGeneratedLastTick;
                this.getRotorEfficiencyLastTick = getRotorEfficiencyLastTick;
                this.getEnergyStored = getEnergyStored;
                this.forgeEnergyEnumArg = forgeEnergyEnumArg;
            }

            static ZeroCoreReflectCache inspect(Class<?> type) {
                Method energyStoredMethod = null;
                Object feEnum = null;
                try {
                    for (Method m : type.getMethods()) {
                        if (!"getEnergyStored".equals(m.getName()) || m.getParameterCount() != 1) continue;
                        Class<?> pt = m.getParameterTypes()[0];
                        if (pt.isEnum()) {
                            for (Object c : pt.getEnumConstants()) {
                                if ("ForgeEnergy".equals(String.valueOf(c))) {
                                    energyStoredMethod = m;
                                    feEnum = c;
                                    break;
                                }
                            }
                        }
                        if (energyStoredMethod != null) break;
                    }
                } catch (Throwable ignored) {
                    // Safe ignore
                }
                return new ZeroCoreReflectCache(
                        findZeroArg(type, "isMachineAssembled"),
                        findZeroArg(type, "isConnected"),
                        findZeroArg(type, "isMultiblockSaveDelegate"),
                        findZeroArg(type, "getMultiblockController"),
                        findZeroArg(type, "isAssembled"),
                        findZeroArg(type, "isAssembledAndActive"),
                        findZeroArg(type, "isMachineActive"),
                        findZeroArg(type, "getFuelAmount"),
                        findZeroArg(type, "getWasteAmount"),
                        findZeroArg(type, "getFuelHeatValue"),
                        findZeroArg(type, "getReactorHeatValue"),
                        findZeroArg(type, "getRotorSpeed"),
                        findZeroArg(type, "isInductorEngaged"),
                        findZeroArg(type, "getEnergyGeneratedLastTick"),
                        findZeroArg(type, "getRotorEfficiencyLastTick"),
                        energyStoredMethod,
                        feEnum
                );
            }

            private static Method findZeroArg(Class<?> type, String name) {
                try {
                    Method m = type.getMethod(name);
                    return m.getParameterCount() == 0 ? m : null;
                } catch (Throwable ignored) {
                    return null;
                }
            }
        }

        private LiveWorldBridge() {
        }

        static Path getGameDirectory() {
            Minecraft mc = Minecraft.getInstance();
            return (mc != null && mc.gameDirectory != null) ? mc.gameDirectory.toPath() : null;
        }

        static boolean isOnClientOrServerThread() {
            try {
                Minecraft mc = Minecraft.getInstance();
                if (mc == null) return false;
                if (mc.isSameThread()) return true;
                if (mc.hasSingleplayerServer()) {
                    IntegratedServer srv = mc.getSingleplayerServer();
                    if (srv != null && srv.isSameThread()) return true;
                }
            } catch (LinkageError | RuntimeException ignored) {
                return false;
            }
            return false;
        }

        static Integer getServerTickCount() {
            try {
                Minecraft mc = Minecraft.getInstance();
                if (mc != null && mc.hasSingleplayerServer()) {
                    IntegratedServer srv = mc.getSingleplayerServer();
                    if (srv != null) return srv.getTickCount();
                }
            } catch (LinkageError | RuntimeException ignored) {
                return null;
            }
            return null;
        }

        static JsonObject capture(int x, int y, int z, String dimension) {
            try {
                Minecraft mc = Minecraft.getInstance();
                if (mc == null) return JsonUtil.err("NO_CLIENT", "Minecraft instance is null");
                BlockPos pos = new BlockPos(x, y, z);

                // Prefer authoritative integrated ServerLevel when running singleplayer.
                if (mc.hasSingleplayerServer()) {
                    IntegratedServer srv = mc.getSingleplayerServer();
                    if (srv != null) {
                        Supplier<JsonObject> task = () -> {
                            ServerLevel level = resolveServerLevel(srv, mc.level, dimension);
                            if (level == null) {
                                return JsonUtil.err("NO_LEVEL", "ServerLevel unavailable");
                            }
                            return captureFromLevel(level, pos, true);
                        };
                        return srv.isSameThread()
                                ? task.get()
                                : srv.submit(task).get(SNAPSHOT_TIMEOUT_MS, TimeUnit.MILLISECONDS);
                    }
                }

                Supplier<JsonObject> clientTask = () -> {
                    ClientLevel level = mc.level;
                    if (level == null) {
                        return JsonUtil.err("NO_WORLD", "Client is not in a world");
                    }
                    return captureFromLevel(level, pos, false);
                };
                return mc.isSameThread()
                        ? clientTask.get()
                        : mc.submit(clientTask).get(SNAPSHOT_TIMEOUT_MS, TimeUnit.MILLISECONDS);
            } catch (Exception e) {
                return JsonUtil.err("SNAPSHOT_ERROR", "Snapshot failed at (" + x + "," + y + "," + z + "): " + e.getMessage());
            }
        }

        static List<JsonObject> captureBatch(int[] xs, int[] ys, int[] zs, String dimension) {
            int n = xs.length;
            try {
                Minecraft mc = Minecraft.getInstance();
                if (mc == null) {
                    List<JsonObject> errs = new ArrayList<>(n);
                    for (int i = 0; i < n; i++) {
                        errs.add(JsonUtil.err("NO_CLIENT", "Minecraft instance is null"));
                    }
                    return errs;
                }

                if (mc.hasSingleplayerServer()) {
                    IntegratedServer srv = mc.getSingleplayerServer();
                    if (srv != null) {
                        Supplier<List<JsonObject>> task = () -> {
                            ServerLevel level = resolveServerLevel(srv, mc.level, dimension);
                            if (level == null) {
                                List<JsonObject> errs = new ArrayList<>(n);
                                for (int i = 0; i < n; i++) {
                                    errs.add(JsonUtil.err("NO_LEVEL", "ServerLevel unavailable"));
                                }
                                return errs;
                            }
                            return captureBatchFromLevel(level, xs, ys, zs, true);
                        };
                        return srv.isSameThread()
                                ? task.get()
                                : srv.submit(task).get(SNAPSHOT_TIMEOUT_MS, TimeUnit.MILLISECONDS);
                    }
                }

                Supplier<List<JsonObject>> clientTask = () -> {
                    ClientLevel level = mc.level;
                    if (level == null) {
                        List<JsonObject> errs = new ArrayList<>(n);
                        for (int i = 0; i < n; i++) {
                            errs.add(JsonUtil.err("NO_WORLD", "Client is not in a world"));
                        }
                        return errs;
                    }
                    return captureBatchFromLevel(level, xs, ys, zs, false);
                };
                return mc.isSameThread()
                        ? clientTask.get()
                        : mc.submit(clientTask).get(SNAPSHOT_TIMEOUT_MS, TimeUnit.MILLISECONDS);
            } catch (Exception e) {
                List<JsonObject> errs = new ArrayList<>(n);
                for (int i = 0; i < n; i++) {
                    errs.add(JsonUtil.err("SNAPSHOT_ERROR",
                            "Batch snapshot failed at (" + xs[i] + "," + ys[i] + "," + zs[i] + "): " + e.getMessage()));
                }
                return errs;
            }
        }

        private static List<JsonObject> captureBatchFromLevel(
                Level level, int[] xs, int[] ys, int[] zs, boolean authoritative) {
            int n = xs.length;
            List<JsonObject> out = new ArrayList<>(n);
            BlockPos.MutableBlockPos cursor = new BlockPos.MutableBlockPos();
            for (int i = 0; i < n; i++) {
                cursor.set(xs[i], ys[i], zs[i]);
                out.add(captureFromLevel(level, cursor, authoritative));
            }
            return out;
        }

        private static ServerLevel resolveServerLevel(IntegratedServer srv, ClientLevel clientLevel, String dim) {
            if (dim != null && !dim.isEmpty()) {
                Identifier targetId = Identifier.tryParse(dim);
                if (targetId != null) {
                    for (ResourceKey<Level> key : srv.levelKeys()) {
                        if (key.identifier().equals(targetId)) {
                            return srv.getLevel(key);
                        }
                    }
                }
            }
            if (clientLevel != null) {
                ServerLevel sl = srv.getLevel(clientLevel.dimension());
                if (sl != null) return sl;
            }
            return srv.overworld();
        }

        private static JsonObject captureFromLevel(Level level, BlockPos pos, boolean authoritative) {
            JsonObject out = JsonUtil.ok();
            out.addProperty("x", pos.getX());
            out.addProperty("y", pos.getY());
            out.addProperty("z", pos.getZ());
            out.addProperty("dimension", level.dimension().identifier().toString());
            out.addProperty("authoritative", authoritative);
            boolean loaded = level.isLoaded(pos);
            out.addProperty("loaded", loaded);
            if (!loaded) {
                out.addProperty("blockId", "minecraft:air");
                out.add("properties", new JsonObject());
                out.addProperty("hasBlockEntity", false);
                return out;
            }

            BlockState state = level.getBlockState(pos);
            String blockId = BuiltInRegistries.BLOCK.getKey(state.getBlock()).toString();
            JsonObject props = new JsonObject();
            StringBuilder sb = new StringBuilder(blockId);
            var propList = state.getProperties();
            if (!propList.isEmpty()) {
                sb.append('[');
                boolean first = true;
                for (Property<?> prop : propList) {
                    if (!first) sb.append(',');
                    first = false;
                    String pv = propertyValueString(state, prop);
                    props.addProperty(prop.getName(), pv);
                    sb.append(prop.getName()).append('=').append(pv);
                }
                sb.append(']');
            }
            out.addProperty("blockId", blockId);
            out.addProperty("blockStateString", sb.toString());
            out.add("properties", props);

            BlockEntity be = level.getBlockEntity(pos);
            out.addProperty("hasBlockEntity", be != null);
            if (be != null) {
                try {
                    CompoundTag tag = be.saveWithFullMetadata(level.registryAccess());
                    int[] budget = {MAX_NBT_NODES};
                    out.add("nbt", tagToJson(tag, 0, budget));
                    if (budget[0] <= 0) {
                        out.addProperty("nbtTruncated", true);
                    }
                } catch (Exception e) {
                    out.addProperty("nbtError", e.getMessage() != null ? e.getMessage() : e.toString());
                }
                JsonObject zc = captureZeroCoreMultiblock(be);
                if (zc != null) {
                    out.add("multiblock", zc);
                }
            }

            // NeoForge 26.4 Transfer API capability inspection across null + 6 faces
            JsonObject caps = captureCapabilities(level, pos, state, be);
            out.add("capabilities", caps);
            return out;
        }

        private static JsonObject captureZeroCoreMultiblock(BlockEntity be) {
            try {
                ZeroCoreReflectCache beCache = ZEROCORE_CACHE.get(be.getClass());
                if (beCache.isMachineAssembled == null) return null;
                Object asmRaw = beCache.isMachineAssembled.invoke(be);
                if (!(asmRaw instanceof Boolean assembled)) return null;

                JsonObject mb = new JsonObject();
                mb.addProperty("provider", "zerocore");
                mb.addProperty("assembled", assembled);

                Boolean connected = invokeBoolMethod(be, beCache.isConnected);
                if (connected != null) mb.addProperty("connected", connected);
                Boolean delegate = invokeBoolMethod(be, beCache.isMultiblockSaveDelegate);
                if (delegate != null) mb.addProperty("saveDelegate", delegate);

                if (beCache.getMultiblockController != null) {
                    try {
                        Object optObj = beCache.getMultiblockController.invoke(be);
                        Object ctrl = (optObj instanceof Optional<?> opt) ? opt.orElse(null) : optObj;
                        if (ctrl != null) {
                            ZeroCoreReflectCache ctrlCache = ZEROCORE_CACHE.get(ctrl.getClass());
                            Boolean ctrlAsm = invokeBoolMethod(ctrl, ctrlCache.isAssembled);
                            if (ctrlAsm != null) {
                                mb.addProperty("assembled", assembled && ctrlAsm);
                            }
                            Boolean active = invokeBoolMethod(ctrl, ctrlCache.isAssembledAndActive);
                            if (active == null) active = invokeBoolMethod(ctrl, ctrlCache.isMachineActive);
                            if (active != null) mb.addProperty("active", active);

                            Double fuel = invokeDoubleMethod(ctrl, ctrlCache.getFuelAmount);
                            if (fuel != null) mb.addProperty("fuelAmount", fuel);
                            Double waste = invokeDoubleMethod(ctrl, ctrlCache.getWasteAmount);
                            if (waste != null) mb.addProperty("wasteAmount", waste);
                            Double fuelHeat = invokeOptionalDoubleMethod(ctrl, ctrlCache.getFuelHeatValue);
                            if (fuelHeat != null) mb.addProperty("fuelHeat", fuelHeat);
                            Double reactorHeat = invokeOptionalDoubleMethod(ctrl, ctrlCache.getReactorHeatValue);
                            if (reactorHeat != null) mb.addProperty("reactorHeat", reactorHeat);
                            Double rpm = invokeDoubleMethod(ctrl, ctrlCache.getRotorSpeed);
                            if (rpm != null) mb.addProperty("rotorSpeedRpm", rpm);
                            Boolean coils = invokeBoolMethod(ctrl, ctrlCache.isInductorEngaged);
                            if (coils != null) mb.addProperty("coilsEngaged", coils);
                            Double energyTick = invokeDoubleMethod(ctrl, ctrlCache.getEnergyGeneratedLastTick);
                            if (energyTick != null) mb.addProperty("energyPerTick", energyTick);
                            Double rotorEff = invokeDoubleMethod(ctrl, ctrlCache.getRotorEfficiencyLastTick);
                            if (rotorEff != null) mb.addProperty("rotorEfficiency", rotorEff);

                            Double storedFe = invokeZeroCoreEnergyStored(ctrl, ctrlCache);
                            if (storedFe != null) mb.addProperty("energyStored", storedFe);
                        }
                    } catch (Throwable ignored) {
                        // Controller inspection is additive telemetry; part-level assembled remains authoritative.
                    }
                }
                return mb;
            } catch (Throwable ignored) {
                return null;
            }
        }

        private static Boolean invokeBoolMethod(Object target, Method m) {
            if (m == null) return null;
            try {
                Object r = m.invoke(target);
                return (r instanceof Boolean b) ? b : null;
            } catch (Throwable ignored) {
                return null;
            }
        }

        private static Double invokeDoubleMethod(Object target, Method m) {
            if (m == null) return null;
            try {
                Object r = m.invoke(target);
                if (r instanceof Number n) {
                    double d = n.doubleValue();
                    return Double.isFinite(d) ? d : null;
                }
                return null;
            } catch (Throwable ignored) {
                return null;
            }
        }

        private static Double invokeOptionalDoubleMethod(Object target, Method m) {
            if (m == null) return null;
            try {
                Object r = m.invoke(target);
                if (r instanceof Number n) {
                    double d = n.doubleValue();
                    return Double.isFinite(d) ? d : null;
                }
                if (r != null) {
                    var asD = r.getClass().getMethod("getAsDouble");
                    Object dr = asD.invoke(r);
                    if (dr instanceof Number n) {
                        double d = n.doubleValue();
                        return Double.isFinite(d) ? d : null;
                    }
                }
                return null;
            } catch (Throwable ignored) {
                return null;
            }
        }

        private static Double invokeZeroCoreEnergyStored(Object ctrl, ZeroCoreReflectCache cache) {
            if (cache.getEnergyStored == null || cache.forgeEnergyEnumArg == null) return null;
            try {
                Object wa = cache.getEnergyStored.invoke(ctrl, cache.forgeEnergyEnumArg);
                if (wa instanceof Number n) {
                    double d = n.doubleValue();
                    return Double.isFinite(d) ? d : null;
                }
                if (wa != null) {
                    var dv = wa.getClass().getMethod("doubleValue");
                    Object dr = dv.invoke(wa);
                    if (dr instanceof Number n) {
                        double d = n.doubleValue();
                        return Double.isFinite(d) ? d : null;
                    }
                }
            } catch (Throwable ignored) {
                // Safe ignore
            }
            return null;
        }

        private static <T extends Comparable<T>> String propertyValueString(BlockState state, Property<T> prop) {
            return prop.getName(state.getValue(prop));
        }

        private static JsonObject captureCapabilities(Level level, BlockPos pos, BlockState state, BlockEntity be) {
            JsonObject caps = new JsonObject();

            // EnergyHandler (take max across sides/null — shared buffer!)
            JsonObject energySides = new JsonObject();
            long maxEnergy = -1L;
            long maxCap = -1L;
            boolean hasEnergy = false;
            for (Direction dir : SNAPSHOT_DIRS) {
                try {
                    EnergyHandler eh = level.getCapability(Capabilities.Energy.BLOCK, pos, state, be, dir);
                    if (eh == null) continue;
                    hasEnergy = true;
                    long amt = eh.getAmountAsLong();
                    long cap = eh.getCapacityAsLong();
                    JsonObject so = new JsonObject();
                    so.addProperty("amount", amt);
                    so.addProperty("capacity", cap);
                    energySides.add(dir == null ? "null" : dir.getName(), so);
                    if (amt > maxEnergy) maxEnergy = amt;
                    if (cap > maxCap) maxCap = cap;
                } catch (Throwable ignored) {
                    // Mod capability bug must not abort snapshot
                }
            }
            if (hasEnergy) {
                JsonObject eo = new JsonObject();
                eo.addProperty("amount", Math.max(0L, maxEnergy));
                eo.addProperty("capacity", Math.max(0L, maxCap));
                eo.add("sides", energySides);
                caps.add("energy", eo);
            }

            // Item ResourceHandler
            JsonObject itemSides = new JsonObject();
            boolean hasItems = false;
            long bestItemTotal = -1L;
            JsonObject bestItemCounts = null;
            JsonArray bestItemSlots = null;
            for (Direction dir : SNAPSHOT_DIRS) {
                try {
                    ResourceHandler<ItemResource> ih = level.getCapability(Capabilities.Item.BLOCK, pos, state, be, dir);
                    if (ih == null) continue;
                    hasItems = true;
                    int size = Math.min(ih.size(), 256);
                    long sideTotal = 0L;
                    Map<String, Long> sideCounts = new LinkedHashMap<>();
                    JsonArray slotsArr = new JsonArray();
                    for (int i = 0; i < size; i++) {
                        ItemResource res = ih.getResource(i);
                        if (res == null || res.isEmpty()) continue;
                        long amt = ih.getAmountAsLong(i);
                        if (amt <= 0L) continue;
                        String id = BuiltInRegistries.ITEM.getKey(res.getItem()).toString();
                        sideCounts.merge(id, amt, Long::sum);
                        sideTotal += amt;
                        JsonObject slotObj = new JsonObject();
                        slotObj.addProperty("slot", i);
                        slotObj.addProperty("id", id);
                        slotObj.addProperty("count", amt);
                        slotsArr.add(slotObj);
                    }
                    JsonObject countsObj = new JsonObject();
                    for (Map.Entry<String, Long> e : sideCounts.entrySet()) {
                        countsObj.addProperty(e.getKey(), e.getValue());
                    }
                    JsonObject sideObj = new JsonObject();
                    sideObj.addProperty("totalCount", sideTotal);
                    sideObj.add("counts", countsObj);
                    sideObj.add("slots", slotsArr);
                    itemSides.add(dir == null ? "null" : dir.getName(), sideObj);
                    if (sideTotal > bestItemTotal || dir == null) {
                        if (dir == null || !itemSides.has("null")) {
                            bestItemTotal = sideTotal;
                            bestItemCounts = countsObj;
                            bestItemSlots = slotsArr;
                        }
                    }
                } catch (Throwable ignored) {
                    // Mod capability safety
                }
            }
            if (hasItems) {
                JsonObject io = new JsonObject();
                io.addProperty("totalCount", Math.max(0L, bestItemTotal));
                io.add("counts", bestItemCounts != null ? bestItemCounts.deepCopy() : new JsonObject());
                io.add("slots", bestItemSlots != null ? bestItemSlots.deepCopy() : new JsonArray());
                io.add("sides", itemSides);
                caps.add("items", io);
            }

            // Fluid ResourceHandler
            JsonObject fluidSides = new JsonObject();
            boolean hasFluids = false;
            long bestFluidTotal = -1L;
            JsonObject bestFluidAmounts = null;
            JsonArray bestTanks = null;
            for (Direction dir : SNAPSHOT_DIRS) {
                try {
                    ResourceHandler<FluidResource> fh = level.getCapability(Capabilities.Fluid.BLOCK, pos, state, be, dir);
                    if (fh == null) continue;
                    hasFluids = true;
                    int size = Math.min(fh.size(), 64);
                    long sideTotal = 0L;
                    Map<String, Long> sideAmounts = new LinkedHashMap<>();
                    JsonArray tanksArr = new JsonArray();
                    for (int i = 0; i < size; i++) {
                        FluidResource res = fh.getResource(i);
                        if (res == null || res.isEmpty()) continue;
                        long amt = fh.getAmountAsLong(i);
                        if (amt <= 0L) continue;
                        String id = BuiltInRegistries.FLUID.getKey(res.getFluid()).toString();
                        sideAmounts.merge(id, amt, Long::sum);
                        sideTotal += amt;
                        JsonObject tObj = new JsonObject();
                        tObj.addProperty("tank", i);
                        tObj.addProperty("id", id);
                        tObj.addProperty("amount", amt);
                        tanksArr.add(tObj);
                    }
                    JsonObject amtsObj = new JsonObject();
                    for (Map.Entry<String, Long> e : sideAmounts.entrySet()) {
                        amtsObj.addProperty(e.getKey(), e.getValue());
                    }
                    JsonObject sideObj = new JsonObject();
                    sideObj.addProperty("totalMb", sideTotal);
                    sideObj.add("amounts", amtsObj);
                    sideObj.add("tanks", tanksArr);
                    fluidSides.add(dir == null ? "null" : dir.getName(), sideObj);
                    if (sideTotal > bestFluidTotal || dir == null) {
                        if (dir == null || !fluidSides.has("null")) {
                            bestFluidTotal = sideTotal;
                            bestFluidAmounts = amtsObj;
                            bestTanks = tanksArr;
                        }
                    }
                } catch (Throwable ignored) {
                    // Mod capability safety
                }
            }
            if (hasFluids) {
                JsonObject fo = new JsonObject();
                fo.addProperty("totalMb", Math.max(0L, bestFluidTotal));
                fo.add("amounts", bestFluidAmounts != null ? bestFluidAmounts.deepCopy() : new JsonObject());
                fo.add("tanks", bestTanks != null ? bestTanks.deepCopy() : new JsonArray());
                fo.add("sides", fluidSides);
                caps.add("fluids", fo);
            }

            return caps;
        }

        private static JsonElement tagToJson(Tag tag, int depth, int[] budget) {
            if (tag == null || budget[0] <= 0 || depth > MAX_NBT_DEPTH) {
                return JsonNull.INSTANCE;
            }
            budget[0]--;
            if (tag instanceof CompoundTag ct) {
                JsonObject o = new JsonObject();
                for (String key : ct.keySet()) {
                    if (budget[0] <= 0) break;
                    o.add(key, tagToJson(ct.get(key), depth + 1, budget));
                }
                return o;
            }
            if (tag instanceof ListTag lt) {
                JsonArray a = new JsonArray();
                int n = Math.min(lt.size(), MAX_ARRAY_PREVIEW);
                for (int i = 0; i < n && budget[0] > 0; i++) {
                    a.add(tagToJson(lt.get(i), depth + 1, budget));
                }
                return a;
            }
            if (tag instanceof ByteArrayTag ba) {
                JsonArray a = new JsonArray();
                byte[] arr = ba.getAsByteArray();
                int n = Math.min(arr.length, MAX_ARRAY_PREVIEW);
                for (int i = 0; i < n; i++) a.add(arr[i]);
                return a;
            }
            if (tag instanceof IntArrayTag ia) {
                JsonArray a = new JsonArray();
                int[] arr = ia.getAsIntArray();
                int n = Math.min(arr.length, MAX_ARRAY_PREVIEW);
                for (int i = 0; i < n; i++) a.add(arr[i]);
                return a;
            }
            if (tag instanceof LongArrayTag la) {
                JsonArray a = new JsonArray();
                long[] arr = la.getAsLongArray();
                int n = Math.min(arr.length, MAX_ARRAY_PREVIEW);
                for (int i = 0; i < n; i++) a.add(arr[i]);
                return a;
            }
            if (tag instanceof NumericTag nt) {
                byte id = nt.getId();
                if (id == Tag.TAG_FLOAT || id == Tag.TAG_DOUBLE) {
                    double d = nt.doubleValue();
                    return Double.isFinite(d) ? new JsonPrimitive(d) : JsonNull.INSTANCE;
                }
                return new JsonPrimitive(nt.longValue());
            }
            if (tag instanceof StringTag st) {
                return new JsonPrimitive(st.value());
            }
            return new JsonPrimitive(tag.toString());
        }

        static JsonObject currentScreenInfo() {
            JsonObject out = new JsonObject();
            try {
                Minecraft mc = Minecraft.getInstance();
                if (mc == null) return out;
                Supplier<JsonObject> fn = () -> {
                    JsonObject info = new JsonObject();
                    var screen = mc.gui != null ? mc.gui.screen() : null;
                    if (screen != null) {
                        info.addProperty("screenClass", screen.getClass().getName());
                        info.addProperty("title", screen.getTitle() != null ? screen.getTitle().getString() : "");
                    }
                    return info;
                };
                return mc.isSameThread() ? fn.get() : mc.submit(fn).get(2000L, TimeUnit.MILLISECONDS);
            } catch (Exception ignored) {
                return out;
            }
        }

        static void closeScreen() {
            Minecraft mc = Minecraft.getInstance();
            if (mc == null) return;
            Runnable r = () -> {
                if (mc.player != null) {
                    mc.player.closeContainer();
                }
                if (mc.gui != null) {
                    mc.gui.setScreen(null);
                }
            };
            if (mc.isSameThread()) r.run();
            else mc.execute(r);
        }
    }
}
