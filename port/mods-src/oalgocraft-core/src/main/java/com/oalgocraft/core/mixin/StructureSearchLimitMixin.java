package com.oalgocraft.core.mixin;

import com.llamalad7.mixinextras.injector.wrapmethod.WrapMethod;
import com.llamalad7.mixinextras.injector.wrapoperation.Operation;
import com.mojang.datafixers.util.Pair;
import com.oalgocraft.core.worldgen.locate.StructureSearchLimit;
import java.util.Set;
import java.util.stream.Collectors;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Holder;
import net.minecraft.core.HolderSet;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.level.ChunkPos;
import net.minecraft.world.level.LevelReader;
import net.minecraft.world.level.StructureManager;
import net.minecraft.world.level.chunk.ChunkGenerator;
import net.minecraft.world.level.levelgen.structure.Structure;
import net.minecraft.world.level.levelgen.structure.placement.RandomSpreadStructurePlacement;
import net.minecraft.world.level.levelgen.structure.placement.StructurePlacement;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

/**
 * Limits the time of {@code /locate}, explorer maps, cartographer trades and eyes of ender, and
 * skips placement-excluded candidate chunks (e.g. {@code AdvancedRandomSpread} super-exclusion
 * zones or vanilla exclusion zones) before {@code StructureCheck} or blocking
 * {@code ChunkStatus.STRUCTURE_STARTS} chunk loads run.
 */
@Mixin(ChunkGenerator.class)
public abstract class StructureSearchLimitMixin {
    @WrapMethod(method = "findNearestMapStructure")
    private Pair<BlockPos, Holder<Structure>> oalgocraft$limitSearch(ServerLevel level, HolderSet<Structure> structures,
            BlockPos pos, int radius, boolean createReference, Operation<Pair<BlockPos, Holder<Structure>>> original) {
        return StructureSearchLimit.run(
                () -> structures.stream().map(Holder::getRegisteredName).collect(Collectors.joining(", ")),
                () -> original.call(level, structures, pos, radius, createReference));
    }

    @Inject(
            method = "getNearestGeneratedStructure(Ljava/util/Set;Lnet/minecraft/world/level/LevelReader;Lnet/minecraft/world/level/StructureManager;IIIZJLnet/minecraft/world/level/levelgen/structure/placement/RandomSpreadStructurePlacement;)Lcom/mojang/datafixers/util/Pair;",
            at = @At("HEAD"),
            cancellable = true
    )
    private static void oalgocraft$stopExpiredRingSearch(
            Set<Holder<Structure>> structures,
            LevelReader level,
            StructureManager structureManager,
            int chunkX,
            int chunkZ,
            int ring,
            boolean skipKnownStructures,
            long seed,
            RandomSpreadStructurePlacement placement,
            CallbackInfoReturnable<Pair<BlockPos, Holder<Structure>>> cir
    ) {
        if (StructureSearchLimit.isOver()) {
            cir.setReturnValue(null);
        }
    }

    @Inject(
            method = "getStructureGeneratingAt(Ljava/util/Set;Lnet/minecraft/world/level/LevelReader;Lnet/minecraft/world/level/StructureManager;ZLnet/minecraft/world/level/levelgen/structure/placement/StructurePlacement;Lnet/minecraft/world/level/ChunkPos;)Lcom/mojang/datafixers/util/Pair;",
            at = @At("HEAD"),
            cancellable = true
    )
    private static void oalgocraft$preFilterCandidateChunk(
            Set<Holder<Structure>> structures,
            LevelReader level,
            StructureManager structureManager,
            boolean skipKnownStructures,
            StructurePlacement placement,
            ChunkPos chunkPos,
            CallbackInfoReturnable<Pair<BlockPos, Holder<Structure>>> cir
    ) {
        if (StructureSearchLimit.isOver()) {
            cir.setReturnValue(null);
            return;
        }
        if (level instanceof ServerLevel serverLevel
                && placement != null
                && !placement.isStructureChunk(
                        serverLevel.getChunkSource().getGeneratorState(),
                        chunkPos.x(),
                        chunkPos.z())) {
            cir.setReturnValue(null);
        }
    }

    @Inject(
            method = "getStructureGeneratingAt(Ljava/util/Set;Lnet/minecraft/world/level/LevelReader;Lnet/minecraft/world/level/StructureManager;ZLnet/minecraft/world/level/levelgen/structure/placement/StructurePlacement;Lnet/minecraft/world/level/ChunkPos;)Lcom/mojang/datafixers/util/Pair;",
            at = @At(
                    value = "INVOKE",
                    target = "Lnet/minecraft/world/level/LevelReader;getChunk(IILnet/minecraft/world/level/chunk/status/ChunkStatus;)Lnet/minecraft/world/level/chunk/ChunkAccess;"
            ),
            cancellable = true
    )
    private static void oalgocraft$stopExpiredChunkLoad(
            Set<Holder<Structure>> structures,
            LevelReader level,
            StructureManager structureManager,
            boolean skipKnownStructures,
            StructurePlacement placement,
            ChunkPos chunkPos,
            CallbackInfoReturnable<Pair<BlockPos, Holder<Structure>>> cir
    ) {
        if (StructureSearchLimit.isOver()) {
            cir.setReturnValue(null);
        }
    }
}
