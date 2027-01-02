package com.oalgocraft.createcontrol.server;

import com.oalgocraft.createcontrol.model.MachineCategory;
import com.oalgocraft.createcontrol.model.MachineEntry;
import com.oalgocraft.createcontrol.mixin.ControlledContraptionEntityAccessor;
import com.simibubi.create.Create;
import com.simibubi.create.content.contraptions.AbstractContraptionEntity;
import com.simibubi.create.content.contraptions.ControlledContraptionEntity;
import com.simibubi.create.content.kinetics.base.KineticBlockEntity;
import com.simibubi.create.content.kinetics.belt.BeltBlockEntity;
import com.simibubi.create.content.trains.entity.CarriageContraptionEntity;
import com.simibubi.create.content.trains.entity.Train;
import com.simibubi.create.foundation.blockEntity.SmartBlockEntity;
import it.unimi.dsi.fastutil.objects.Object2FloatOpenHashMap;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.UUID;
import net.minecraft.core.BlockPos;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.resources.Identifier;
import net.minecraft.resources.ResourceKey;
import net.minecraft.server.MinecraftServer;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.entity.BlockEntity;
import net.minecraft.world.level.chunk.LevelChunk;

/**
 * Builds the list of machines from everything that is loaded. Unloaded machines cost nothing and are not listed.
 *
 * <p>Must run between two ticks: Create Threaded Trains changes the train list on its own thread during a tick.
 */
public final class MachineScanner {
    private static final Identifier CONTRAPTION_ICON = Identifier.fromNamespaceAndPath("create", "mechanical_bearing");
    private static final Identifier TRAIN_ICON = Identifier.fromNamespaceAndPath("create", "track_station");

    private final TickSampler sampler;
    private Map<MachineTarget, Integer> ids = new HashMap<>();
    private Map<Integer, MachineTarget> targets = Map.of();
    private int nextId;

    MachineScanner(TickSampler sampler) {
        this.sampler = sampler;
    }

    private static final ClassValue<Boolean> CREATE_MACHINE_CLASS = new ClassValue<>() {
        @Override
        protected Boolean computeValue(Class<?> type) {
            return SmartBlockEntity.class.isAssignableFrom(type) || type.getName().startsWith("zeh.createlowheated.");
        }
    };

    /** Create and its addons: fast path on SmartBlockEntity plus cached check for first-party Create addon BEs. */
    public static boolean isCreateMachine(BlockEntity blockEntity) {
        return blockEntity != null && (blockEntity instanceof SmartBlockEntity || CREATE_MACHINE_CLASS.get(blockEntity.getClass()));
    }

    /** Machines on a ship are shown where the ship is. */
    private static BlockPos worldPosition(ServerLevel level, BlockPos pos) {
        return VoidRescue.SABLE ? SableMachines.worldPosition(level, pos) : pos;
    }

    /** Nobody is looking: old ids must not work any more. */
    void clear() {
        this.ids = new HashMap<>();
        this.targets = Map.of();
    }

    MachineTarget target(int id) {
        return this.targets.get(id);
    }

    List<MachineEntry> scan(MinecraftServer server) {
        Scan scan = new Scan();
        for (ServerLevel level : server.getAllLevels()) {
            scan.addLevel(level);
        }
        if (Create.RAILWAYS.trains != null) {
            for (Train train : Create.RAILWAYS.trains.values()) {
                if (!train.invalid) {
                    scan.addTrain(train);
                }
            }
        }
        // Keeps the ids of machines that are still there, so a selection survives a refresh.
        this.ids = scan.ids;
        this.targets = scan.targets;
        return scan.entries;
    }

    private final class Scan {
        private final List<MachineEntry> entries = new ArrayList<>();
        private final Map<MachineTarget, Integer> ids = new HashMap<>();
        private final Map<Integer, MachineTarget> targets = new HashMap<>();
        private final Map<UUID, Float> carriageMicros = new HashMap<>();

        private int id(MachineTarget target) {
            Integer known = MachineScanner.this.ids.get(target);
            int id = known != null ? known : MachineScanner.this.nextId++;
            this.ids.put(target, id);
            this.targets.put(id, target);
            return id;
        }

        private void addLevel(ServerLevel level) {
            List<BlockEntity> machines = new ArrayList<>();
            level.getChunkSource().chunkMap.forEachReadyToSendChunk(chunk -> collect(chunk, machines));

            // A belt is one machine, but every segment is a block entity: count them all on the controller when loaded.
            Object2FloatOpenHashMap<BlockPos> beltMicros = null;
            boolean[] foldedBelt = null;
            for (int i = 0, n = machines.size(); i < n; i++) {
                BlockEntity machine = machines.get(i);
                if (machine instanceof BeltBlockEntity belt && !belt.isController()) {
                    BeltBlockEntity controller = belt.getControllerBE();
                    if (controller != null && !controller.isRemoved()) {
                        if (beltMicros == null) {
                            beltMicros = new Object2FloatOpenHashMap<>();
                            foldedBelt = new boolean[n];
                        }
                        beltMicros.addTo(controller.getBlockPos(), MachineScanner.this.sampler.microsPerTick(belt));
                        foldedBelt[i] = true;
                    }
                }
            }
            for (int i = 0, n = machines.size(); i < n; i++) {
                if (foldedBelt != null && foldedBelt[i]) {
                    continue;
                }
                BlockEntity machine = machines.get(i);
                float extra = beltMicros == null ? 0F : beltMicros.getFloat(machine.getBlockPos());
                this.addBlock(level, machine, extra);
            }

            for (Entity entity : level.getAllEntities()) {
                if (entity instanceof CarriageContraptionEntity carriage && carriage.trainId != null) {
                    this.carriageMicros.merge(carriage.trainId, MachineScanner.this.sampler.microsPerTick(carriage), Float::sum);
                } else if (entity instanceof AbstractContraptionEntity contraption && contraption.isAlive()) {
                    this.addContraption(level, contraption);
                }
            }
        }

        private static void collect(LevelChunk chunk, List<BlockEntity> machines) {
            for (BlockEntity blockEntity : chunk.getBlockEntities().values()) {
                if (isCreateMachine(blockEntity) && !blockEntity.isRemoved()) {
                    machines.add(blockEntity);
                }
            }
        }

        private void addBlock(ServerLevel level, BlockEntity machine, float extraMicros) {
            MachineCategory category = MachineCategory.LOGISTICS;
            float rpm = 0;
            float stress = 0;
            if (machine instanceof KineticBlockEntity kinetic) {
                float impact = kinetic.calculateStressApplied();
                float capacity = kinetic.calculateAddedStressCapacity();
                category = MachineCategory.ofKinetic(impact, capacity);
                rpm = kinetic.getSpeed();
                stress = switch (category) {
                    case GENERATOR -> capacity * Math.abs(kinetic.getGeneratedSpeed());
                    case MACHINE -> -impact * Math.abs(kinetic.getTheoreticalSpeed());
                    default -> 0;
                };
            }
            var block = machine.getBlockState().getBlock();
            BlockPos pos = machine.getBlockPos().immutable();
            this.entries.add(new MachineEntry(this.id(new MachineTarget.OfBlock(level.dimension(), pos, block)), category,
                    BuiltInRegistries.BLOCK.getKey(block), block.getName(), MachineOwners.ownerOf(machine), level.dimension().identifier(),
                    Optional.of(worldPosition(level, pos)), MachineScanner.this.sampler.microsPerTick(machine) + extraMicros, rpm, stress));
        }

        private void addContraption(ServerLevel level, AbstractContraptionEntity contraption) {
            Identifier icon = CONTRAPTION_ICON;
            if (contraption instanceof ControlledContraptionEntity) {
                BlockPos controller = ((ControlledContraptionEntityAccessor) contraption).createControl$getControllerPos();
                if (controller != null && level.isLoaded(controller)) {
                    BlockEntity machine = level.getBlockEntity(controller);
                    if (isCreateMachine(machine)) {
                        icon = BuiltInRegistries.BLOCK.getKey(machine.getBlockState().getBlock());
                    }
                }
            }
            this.entries.add(new MachineEntry(this.id(new MachineTarget.OfContraption(level.dimension(), contraption.getUUID())),
                    MachineCategory.CONTRAPTION, icon, contraption.getName(), MachineOwners.ownerOf(contraption),
                    level.dimension().identifier(), Optional.of(worldPosition(level, contraption.blockPosition())),
                    MachineScanner.this.sampler.microsPerTick(contraption), 0, 0));
        }

        private void addTrain(Train train) {
            List<ResourceKey<Level>> dimensions = train.getPresentDimensions();
            ResourceKey<Level> dimension = dimensions.isEmpty() ? Level.OVERWORLD : dimensions.getFirst();
            Optional<BlockPos> pos = dimensions.isEmpty() ? Optional.empty() : train.getPositionInDimension(dimension);
            this.entries.add(new MachineEntry(this.id(new MachineTarget.OfTrain(train.id)), MachineCategory.TRAIN, TRAIN_ICON, train.name,
                    MachineOwners.nameOf(train.owner), dimension.identifier(), pos,
                    this.carriageMicros.getOrDefault(train.id, 0F), 0, 0));
        }
    }
}
