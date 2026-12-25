package com.oalgocraft.core.mixin;

import com.llamalad7.mixinextras.injector.wrapmethod.WrapMethod;
import com.llamalad7.mixinextras.injector.wrapoperation.Operation;
import com.oalgocraft.core.worldgen.locate.StructureSearchLimit;
import java.util.List;
import net.minecraft.core.BlockPos;
import net.minecraft.core.HolderSet;
import net.minecraft.server.level.ServerLevel;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Pseudo;

/** Limits the time of the search that Supplementaries has for adventurer maps and road signs. */
@Pseudo
@Mixin(targets = "net.mehvahdjukaar.supplementaries.common.worldgen.StructureLocator", remap = false)
public abstract class SupplementariesSearchLimitMixin {
    @WrapMethod(method = "findNearestStructures(Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/core/HolderSet;"
            + "Lnet/minecraft/core/BlockPos;IZIIZ)Ljava/util/List;", require = 0)
    private static List<?> oalgocraft$limitSearch(ServerLevel level, HolderSet<?> structures, BlockPos pos, int radius,
            boolean createReference, int maxStructures, int amount, boolean exitEarly, Operation<List<?>> original) {
        return StructureSearchLimit.run(() -> "a structure for a map or road sign of Supplementaries",
                () -> original.call(level, structures, pos, radius, createReference, maxStructures, amount, exitEarly));
    }
}
