package com.oalgocraft.core.mixin;

import com.llamalad7.mixinextras.injector.wrapmethod.WrapMethod;
import com.llamalad7.mixinextras.injector.wrapoperation.Operation;
import com.mojang.datafixers.util.Pair;
import com.oalgocraft.core.worldgen.locate.StructureSearchLimit;
import java.util.stream.Collectors;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Holder;
import net.minecraft.core.HolderSet;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.level.chunk.ChunkGenerator;
import net.minecraft.world.level.levelgen.structure.Structure;
import org.spongepowered.asm.mixin.Mixin;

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
}
