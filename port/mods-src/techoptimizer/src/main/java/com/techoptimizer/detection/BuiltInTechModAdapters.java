package com.techoptimizer.detection;

import com.techoptimizer.api.TechMachineCategory;
import com.techoptimizer.api.TechModAdapter;
import java.util.List;

/**
 * Built-in {@link TechModAdapter} implementations for major Minecraft tech mods and
 * OalgoCraft MC 26.4 mod suites (including addon aliases and beam/multiblock protection).
 */
public final class BuiltInTechModAdapters {
    private BuiltInTechModAdapters() {}

    public static List<TechModAdapter> createAll() {
        return List.of(
            new CreateAdapter(),
            new MekanismAdapter(),
            new Ae2Adapter(),
            new RefinedStorageAdapter(),
            new ThermalAdapter(),
            new ImmersiveEngineeringAdapter(),
            new IndustrialForegoingAdapter(),
            new GregTechAdapter(),
            new ModernIndustrializationAdapter(),
            new PowahAdapter(),
            new EnderIoAdapter(),
            new PneumaticCraftAdapter(),
            new FluxNetworksAdapter(),
            new RfToolsAdapter(),
            new OritechAdapter(),
            new NuclearCraftNeohaulAdapter(),
            new StorageLogisticsAdapter()
        );
    }

    public static final class CreateAdapter extends AbstractTechModAdapter {
        public CreateAdapter() {
            super(
                "create",
                "createaddition",
                "createcasing",
                "createdieselgenerators",
                "createnuclear",
                "create_new_age",
                "createoreexcavation",
                "create_connected",
                "create_enchantment_industry",
                "create_mechanical_extruder",
                "create_power_loader",
                "create_hypertube",
                "create_train_parts",
                "create_central_kitchen",
                "create_dragons_plus",
                "createbionics",
                "copycats",
                "createdeco",
                "bellsandwhistles",
                "create_bb",
                "createlazytick",
                "createstockbridge"
            );
        }

        @Override
        protected TechMachineCategory classifyByName(String lowerName) {
            if (containsAny(lowerName, "reactor", "turbine", "boiler", "diesel_engine")) {
                return TechMachineCategory.MULTIBLOCK;
            }
            if (containsAny(lowerName, "fluid_pipe", "mechanical_pump", "spout", "hose_pulley", "item_drain")) {
                return TechMachineCategory.FLUID_PIPE;
            }
            if (containsAny(lowerName, "belt", "chute", "funnel", "mechanical_arm", "brass_tunnel", "andesite_tunnel")) {
                return TechMachineCategory.ITEM_CONDUIT;
            }
            if (containsAny(lowerName, "shaft", "cogwheel", "gearbox", "clutch", "gearshift", "chain_drive", "gantry", "flywheel", "wire", "connector")) {
                return TechMachineCategory.ENERGY_CABLE;
            }
            if (containsAny(lowerName, "steam_engine", "water_wheel", "windmill", "hand_crank", "generator", "alternator", "motor")) {
                return TechMachineCategory.GENERATOR;
            }
            if (containsAny(lowerName, "fluid_tank", "vault", "depot", "basin")) {
                return TechMachineCategory.STORAGE;
            }
            return super.classifyByName(lowerName);
        }

        @Override
        public boolean isCacheUnsafeId(String normalizedBlockEntityId) {
            if (normalizedBlockEntityId == null) {
                return false;
            }
            return containsAny(
                normalizedBlockEntityId,
                "mechanical_arm",
                "depot",
                "basin",
                "belt",
                "fluid_tank",
                "deployer"
            );
        }
    }

    public static final class MekanismAdapter extends AbstractTechModAdapter {
        public MekanismAdapter() {
            super(
                "mekanism",
                "mekanismgenerators",
                "mekanismtools",
                "mekanism_extras",
                "mekanism_lasers",
                "mekanism_turrets",
                "mekanism_unleashed",
                "mekanismadditions",
                "compactmekanismmachinesplus",
                "mekanisticrouters",
                "moremekanismprocessing",
                "mekanismaaa"
            );
        }

        @Override
        protected TechMachineCategory classifyByName(String lowerName) {
            if (containsAny(lowerName, "mechanical_pipe")) {
                return TechMachineCategory.FLUID_PIPE;
            }
            if (containsAny(lowerName, "logistical_transporter", "diversion_transporter", "restrictive_transporter")) {
                return TechMachineCategory.ITEM_CONDUIT;
            }
            if (containsAny(lowerName, "universal_cable", "pressurized_tube", "thermodynamic_conductor")) {
                return TechMachineCategory.ENERGY_CABLE;
            }
            if (containsAny(lowerName, "fission", "fusion", "turbine", "boiler", "induction", "sps", "evaporation", "dynamic_tank", "digital_miner", "quantum_entangloporter")) {
                return TechMachineCategory.MULTIBLOCK;
            }
            return super.classifyByName(lowerName);
        }

        @Override
        public boolean isCriticalVisualId(String normalizedBlockEntityId, TechMachineCategory category) {
            if (normalizedBlockEntityId != null && normalizedBlockEntityId.contains("laser")) {
                return true;
            }
            return super.isCriticalVisualId(normalizedBlockEntityId, category);
        }
    }

    public static final class Ae2Adapter extends AbstractTechModAdapter {
        public Ae2Adapter() {
            super(
                "ae2",
                "extendedae",
                "extendedae_plus",
                "advanced_ae",
                "megacells",
                "appmek",
                "appflux",
                "appex",
                "arseng",
                "appliedtacz",
                "ae2lt",
                "ae2cs",
                "ae2omnicells",
                "ae2wtlib",
                "ae2netanalyser",
                "ae2helpers",
                "ae2importexportcard",
                "merequester",
                "fulleng",
                "schematicenergistics",
                "aeinfinitybooster"
            );
        }

        @Override
        protected TechMachineCategory classifyByName(String lowerName) {
            if (containsAny(lowerName, "cable_bus", "p2p", "interface", "export_bus", "import_bus")) {
                return TechMachineCategory.ITEM_CONDUIT;
            }
            if (containsAny(lowerName, "drive", "chest", "crafting_storage", "energy_cell")) {
                return TechMachineCategory.STORAGE;
            }
            if (containsAny(lowerName, "controller", "quantum", "spatial")) {
                return TechMachineCategory.MULTIBLOCK;
            }
            if (containsAny(lowerName, "inscriber", "charger", "molecular_assembler", "growth_accelerator")) {
                return TechMachineCategory.PROCESSING_MACHINE;
            }
            return super.classifyByName(lowerName);
        }

        @Override
        public boolean isCriticalVisualId(String normalizedBlockEntityId, TechMachineCategory category) {
            if (normalizedBlockEntityId != null
                && containsAny(normalizedBlockEntityId, "controller", "quantum", "spatial")) {
                return true;
            }
            return super.isCriticalVisualId(normalizedBlockEntityId, category);
        }

        @Override
        public boolean isCacheUnsafeId(String normalizedBlockEntityId) {
            if (normalizedBlockEntityId == null) {
                return false;
            }
            return containsAny(
                normalizedBlockEntityId,
                "crafting_monitor",
                "storage_monitor",
                "conversion_monitor",
                "drive"
            );
        }
    }

    public static final class RefinedStorageAdapter extends AbstractTechModAdapter {
        public RefinedStorageAdapter() {
            super(
                "refinedstorage",
                "refinedstorage_curios_integration",
                "refinedstorage_mekanism_integration"
            );
        }

        @Override
        protected TechMachineCategory classifyByName(String lowerName) {
            if (containsAny(lowerName, "cable", "importer", "exporter", "external_storage", "interface")) {
                return TechMachineCategory.ITEM_CONDUIT;
            }
            if (containsAny(lowerName, "disk_drive", "storage", "grid", "controller")) {
                return TechMachineCategory.STORAGE;
            }
            return super.classifyByName(lowerName);
        }
    }

    public static final class ThermalAdapter extends AbstractTechModAdapter {
        public ThermalAdapter() {
            super("thermal", "thermal_foundation", "thermal_expansion", "thermal_dynamics");
        }

        @Override
        protected TechMachineCategory classifyByName(String lowerName) {
            if (containsAny(lowerName, "fluid_duct")) {
                return TechMachineCategory.FLUID_PIPE;
            }
            if (containsAny(lowerName, "item_duct")) {
                return TechMachineCategory.ITEM_CONDUIT;
            }
            if (containsAny(lowerName, "energy_duct")) {
                return TechMachineCategory.ENERGY_CABLE;
            }
            if (containsAny(lowerName, "dynamo")) {
                return TechMachineCategory.GENERATOR;
            }
            return super.classifyByName(lowerName);
        }
    }

    public static final class ImmersiveEngineeringAdapter extends AbstractTechModAdapter {
        public ImmersiveEngineeringAdapter() {
            super(
                "immersiveengineering",
                "immersivepetroleum",
                "immersivetechnology",
                "immersivegeology",
                "immersiveconvergence",
                "immersiveposts",
                "more_immersive_wires",
                "immeng",
                "mystical_garden_cloches",
                "ie_pb_processing",
                "almostunified_ie"
            );
        }

        @Override
        protected TechMachineCategory classifyByName(String lowerName) {
            if (containsAny(
                lowerName,
                "crusher",
                "arc_furnace",
                "excavator",
                "refinery",
                "mixer",
                "squeezer",
                "fermenter",
                "metal_press",
                "assembler",
                "diesel_generator",
                "lightning_rod",
                "coke_oven",
                "blast_furnace",
                "alloy_smelter",
                "silo",
                "tank",
                "pumpjack",
                "distillation_tower",
                "solar_tower",
                "steam_turbine",
                "bucket_wheel",
                "sample_drill",
                "garden_cloche",
                "bottling_machine",
                "auto_workbench",
                "sawmill"
            )) {
                return TechMachineCategory.MULTIBLOCK;
            }
            if (containsAny(lowerName, "conveyor")) {
                return TechMachineCategory.ITEM_CONDUIT;
            }
            if (containsAny(lowerName, "connector", "relay", "capacitor", "transformer")) {
                return TechMachineCategory.ENERGY_CABLE;
            }
            return super.classifyByName(lowerName);
        }
    }

    public static final class IndustrialForegoingAdapter extends AbstractTechModAdapter {
        public IndustrialForegoingAdapter() {
            super("industrialforegoing");
        }
    }

    public static final class GregTechAdapter extends AbstractTechModAdapter {
        public GregTechAdapter() {
            super("gtceu", "gregtech");
        }

        @Override
        protected TechMachineCategory classifyByName(String lowerName) {
            if (containsAny(lowerName, "multiblock", "blast_furnace", "cleanroom", "assembly_line", "fusion", "cracker")) {
                return TechMachineCategory.MULTIBLOCK;
            }
            if (containsAny(lowerName, "cable", "wire")) {
                return TechMachineCategory.ENERGY_CABLE;
            }
            return super.classifyByName(lowerName);
        }
    }

    public static final class ModernIndustrializationAdapter extends AbstractTechModAdapter {
        public ModernIndustrializationAdapter() {
            super("modern_industrialization");
        }
    }

    public static final class PowahAdapter extends AbstractTechModAdapter {
        public PowahAdapter() {
            super("powah");
        }

        @Override
        protected TechMachineCategory classifyByName(String lowerName) {
            if (containsAny(lowerName, "thermo", "magmator", "furnator", "solar", "reactor")) {
                return TechMachineCategory.GENERATOR;
            }
            if (containsAny(lowerName, "energy_cable")) {
                return TechMachineCategory.ENERGY_CABLE;
            }
            if (containsAny(lowerName, "ender_cell", "energy_cell", "ender_gate", "energizing_orb")) {
                return TechMachineCategory.STORAGE;
            }
            if (containsAny(lowerName, "energizing_rod")) {
                return TechMachineCategory.PROCESSING_MACHINE;
            }
            return super.classifyByName(lowerName);
        }

        @Override
        public boolean isCriticalVisualId(String normalizedBlockEntityId, TechMachineCategory category) {
            if (normalizedBlockEntityId != null
                && containsAny(normalizedBlockEntityId, "energizing_orb", "energizing_rod")) {
                return true;
            }
            return super.isCriticalVisualId(normalizedBlockEntityId, category);
        }
    }

    public static final class EnderIoAdapter extends AbstractTechModAdapter {
        public EnderIoAdapter() {
            super("enderio", "endercore");
        }

        @Override
        protected TechMachineCategory classifyByName(String lowerName) {
            if (containsAny(lowerName, "conduit")) {
                return TechMachineCategory.ITEM_CONDUIT;
            }
            if (containsAny(lowerName, "capacitor_bank")) {
                return TechMachineCategory.STORAGE;
            }
            return super.classifyByName(lowerName);
        }
    }

    public static final class PneumaticCraftAdapter extends AbstractTechModAdapter {
        public PneumaticCraftAdapter() {
            super("pneumaticcraft");
        }

        @Override
        protected TechMachineCategory classifyByName(String lowerName) {
            if (containsAny(lowerName, "tube")) {
                return TechMachineCategory.FLUID_PIPE;
            }
            if (containsAny(lowerName, "compressor", "refinery", "thermopneumatic", "assembly")) {
                return TechMachineCategory.PROCESSING_MACHINE;
            }
            return super.classifyByName(lowerName);
        }
    }

    public static final class FluxNetworksAdapter extends AbstractTechModAdapter {
        public FluxNetworksAdapter() {
            super("fluxnetworks");
        }

        @Override
        protected TechMachineCategory classifyByName(String lowerName) {
            if (containsAny(lowerName, "storage")) {
                return TechMachineCategory.STORAGE;
            }
            return TechMachineCategory.ENERGY_CABLE;
        }
    }

    public static final class RfToolsAdapter extends AbstractTechModAdapter {
        public RfToolsAdapter() {
            super(
                "rftoolsbase",
                "rftools",
                "rftoolsutility",
                "rftoolspower",
                "rftoolsbuilder",
                "rftoolsstorage",
                "rftoolscontrol",
                "xnet",
                "xnetgases"
            );
        }
    }

    public static final class OritechAdapter extends AbstractTechModAdapter {
        public OritechAdapter() {
            super("oritech");
        }

        @Override
        protected TechMachineCategory classifyByName(String lowerName) {
            if (containsAny(
                lowerName,
                "accelerator",
                "particle_collector",
                "deep_drill",
                "laser_arm",
                "enderic_laser",
                "refinery",
                "drone_port",
                "machine_core",
                "reactor"
            )) {
                return TechMachineCategory.MULTIBLOCK;
            }
            if (containsAny(lowerName, "fluid_pipe", "pump")) {
                return TechMachineCategory.FLUID_PIPE;
            }
            if (containsAny(lowerName, "item_pipe", "pipe")) {
                return TechMachineCategory.ITEM_CONDUIT;
            }
            if (containsAny(lowerName, "energy_pipe", "cable", "wire", "superconductor")) {
                return TechMachineCategory.ENERGY_CABLE;
            }
            if (containsAny(lowerName, "bio_generator", "fuel_generator", "steam_engine", "solar_panel", "lava_generator", "generator")) {
                return TechMachineCategory.GENERATOR;
            }
            if (containsAny(lowerName, "storage", "tank", "capacitor", "battery")) {
                return TechMachineCategory.STORAGE;
            }
            if (containsAny(lowerName, "foundry", "fragment_forge", "centrifuge", "pulverizer", "assembler", "atomic_forge", "cooler", "enchanter", "placer", "destroyer", "shrinker")) {
                return TechMachineCategory.PROCESSING_MACHINE;
            }
            return super.classifyByName(lowerName);
        }
    }

    public static final class NuclearCraftNeohaulAdapter extends AbstractTechModAdapter {
        public NuclearCraftNeohaulAdapter() {
            super("nuclearcraftneohaul");
        }

        @Override
        protected TechMachineCategory classifyByName(String lowerName) {
            if (containsAny(lowerName, "fission", "fusion", "reactor", "turbine", "heat_exchanger", "condenser", "controller", "irradiator", "salt_fission")) {
                return TechMachineCategory.MULTIBLOCK;
            }
            if (containsAny(
                lowerName,
                "manufactory",
                "alloy_furnace",
                "separator",
                "fuel_reprocessor",
                "melter",
                "supercooler",
                "electrolyzer",
                "pressurizer",
                "crystallizer",
                "chemical_reactor",
                "rock_crusher",
                "extractor",
                "assembler"
            )) {
                return TechMachineCategory.PROCESSING_MACHINE;
            }
            return super.classifyByName(lowerName);
        }
    }

    public static final class StorageLogisticsAdapter extends AbstractTechModAdapter {
        public StorageLogisticsAdapter() {
            super("pipez", "modularrouters", "toms_storage");
        }

        @Override
        protected TechMachineCategory classifyByName(String lowerName) {
            if (containsAny(lowerName, "fluid_pipe")) {
                return TechMachineCategory.FLUID_PIPE;
            }
            if (containsAny(lowerName, "energy_pipe")) {
                return TechMachineCategory.ENERGY_CABLE;
            }
            if (containsAny(lowerName, "item_pipe", "pipe", "router")) {
                return TechMachineCategory.ITEM_CONDUIT;
            }
            if (containsAny(lowerName, "terminal", "storage", "crate", "inventory")) {
                return TechMachineCategory.STORAGE;
            }
            return super.classifyByName(lowerName);
        }
    }
}
