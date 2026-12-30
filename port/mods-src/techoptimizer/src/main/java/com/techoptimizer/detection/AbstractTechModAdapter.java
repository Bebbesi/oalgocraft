package com.techoptimizer.detection;

import com.techoptimizer.api.TechMachineCategory;
import com.techoptimizer.api.TechModAdapter;
import java.util.Locale;
import java.util.Set;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.world.level.block.entity.BlockEntity;
import net.neoforged.fml.ModList;

/**
 * Base implementation for mod-specific {@link TechModAdapter}s.
 * Uses safe mod-presence detection and keyword-based category classification
 * without requiring compile-time dependencies on external tech mods.
 */
public abstract class AbstractTechModAdapter implements TechModAdapter {
    private final String modId;
    private final Set<String> aliasModIds;

    protected AbstractTechModAdapter(String modId, String... aliasModIds) {
        this.modId = modId;
        this.aliasModIds = Set.of(aliasModIds);
    }

    @Override
    public String getModId() {
        return modId;
    }

    public boolean matchesModId(String candidateModId) {
        if (candidateModId == null) {
            return false;
        }
        return modId.equals(candidateModId) || aliasModIds.contains(candidateModId);
    }

    @Override
    public boolean isAvailable() {
        try {
            ModList modList = ModList.get();
            if (modList == null) {
                return false;
            }
            if (modList.isLoaded(modId)) {
                return true;
            }
            for (String alias : aliasModIds) {
                if (modList.isLoaded(alias)) {
                    return true;
                }
            }
            return false;
        } catch (Throwable ignored) {
            return false;
        }
    }

    @Override
    public TechMachineCategory classify(BlockEntity blockEntity) {
        if (blockEntity == null) {
            return TechMachineCategory.OTHER;
        }
        String name = resolveClassificationName(blockEntity);
        return classifyByName(name);
    }

    @Override
    public TechMachineCategory classifyById(String normalizedBlockEntityId, Class<?> blockEntityClass) {
        String combined = blockEntityClass != null
            ? (normalizedBlockEntityId + " " + blockEntityClass.getSimpleName()).toLowerCase(Locale.ROOT)
            : normalizedBlockEntityId;
        return classifyByName(combined);
    }

    protected TechMachineCategory classifyByName(String lowerName) {
        if (containsAny(lowerName, "pipe", "fluid_duct", "fluidduct", "pump", "faucet", "spout", "drain")) {
            return TechMachineCategory.FLUID_PIPE;
        }
        if (containsAny(lowerName, "conduit", "item_duct", "itemduct", "belt", "chute", "funnel", "transporter", "hopper", "importer", "exporter")) {
            return TechMachineCategory.ITEM_CONDUIT;
        }
        if (containsAny(lowerName, "cable", "wire", "coil", "connector", "relay", "flux", "plug", "point", "energy_duct", "shaft", "cogwheel", "gearbox")) {
            return TechMachineCategory.ENERGY_CABLE;
        }
        if (containsAny(lowerName, "multiblock", "controller", "reactor", "turbine", "boiler", "matrix", "evaporation", "blast_furnace", "assembly", "cracker", "distillation")) {
            return TechMachineCategory.MULTIBLOCK;
        }
        if (containsAny(lowerName, "generator", "dynamo", "solar", "wind", "thermo", "magmator", "furnator", "engine", "alternator", "water_wheel", "windmill")) {
            return TechMachineCategory.GENERATOR;
        }
        if (containsAny(lowerName, "tank", "chest", "barrel", "cell", "battery", "capacitor", "drive", "storage", "bin", "drawer", "crate", "depot", "basin", "ender_gate")) {
            return TechMachineCategory.STORAGE;
        }
        if (containsAny(lowerName, "crusher", "smelter", "furnace", "press", "mixer", "centrifuge", "enrich", "infus", "alloy", "assembler", "crafter", "compressor", "sawmill", "pulverizer", "laser", "quarry", "miner", "harvester", "planter", "deployer", "mechanical")) {
            return TechMachineCategory.PROCESSING_MACHINE;
        }
        return TechMachineCategory.OTHER;
    }

    @Override
    public boolean hasStaticVisualAnimation(TechMachineCategory category) {
        return category != TechMachineCategory.STORAGE;
    }

    @Override
    public boolean isCriticalVisualId(String normalizedBlockEntityId, TechMachineCategory category) {
        return category == TechMachineCategory.MULTIBLOCK || category == TechMachineCategory.GENERATOR;
    }

    @Override
    public boolean hasActiveVisualAnimation(BlockEntity blockEntity) {
        if (blockEntity == null) {
            return false;
        }
        return hasStaticVisualAnimation(classify(blockEntity));
    }

    @Override
    public boolean isCriticalVisualBlockEntity(BlockEntity blockEntity) {
        if (blockEntity == null) {
            return false;
        }
        return isCriticalVisualId(resolveClassificationName(blockEntity), classify(blockEntity));
    }

    protected static String resolveClassificationName(BlockEntity blockEntity) {
        try {
            var key = BuiltInRegistries.BLOCK_ENTITY_TYPE.getKey(blockEntity.getType());
            if (key != null) {
                return (key.toString() + " " + blockEntity.getClass().getSimpleName()).toLowerCase(Locale.ROOT);
            }
        } catch (Throwable ignored) {
            // Fall through to class name when registry is unavailable in unit tests.
        }
        return blockEntity.getClass().getName().toLowerCase(Locale.ROOT);
    }

    protected static boolean containsAny(String haystack, String... needles) {
        for (String needle : needles) {
            if (haystack.contains(needle)) {
                return true;
            }
        }
        return false;
    }
}
