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
import net.minecraft.world.level.LevelReader;
import net.minecraft.world.level.StructureManager;
import net.minecraft.world.level.chunk.ChunkGenerator;
import net.minecraft.world.level.levelgen.structure.Structure;
import net.minecraft.world.level.levelgen.structure.placement.RandomSpreadStructurePlacement;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

/** Limits the time of {@code /locate}, explorer maps and eyes of ender. */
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
}
