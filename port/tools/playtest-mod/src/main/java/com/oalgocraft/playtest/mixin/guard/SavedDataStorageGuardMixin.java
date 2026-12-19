package com.oalgocraft.playtest.mixin.guard;

import com.llamalad7.mixinextras.injector.wrapmethod.WrapMethod;
import com.llamalad7.mixinextras.injector.wrapoperation.Operation;
import com.oalgocraft.playtest.PlaytestConfig;
import com.oalgocraft.playtest.PlaytestLogger;
import com.oalgocraft.playtest.PlaytestState;
import net.minecraft.nbt.CompoundTag;
import net.minecraft.nbt.Tag;
import net.minecraft.resources.RegistryOps;
import net.minecraft.world.level.saveddata.SavedData;
import net.minecraft.world.level.saveddata.SavedDataType;
import net.minecraft.world.level.storage.SavedDataStorage;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/**
 * Playtest-only guard around {@link SavedDataStorage#encodeUnchecked} so a single broken
 * {@link SavedData} codec records its exact {@link SavedDataType#id()} instead of crashing
 * server autosave or final shutdown {@code saveAndJoin}. Also gated on
 * {@link PlaytestConfig#PLAYTEST_ENABLED} (in addition to {@link PlaytestState#active}) because
 * {@code ServerStoppingEvent} resets {@code PlaytestState.active} before {@code saveAndJoin} runs.
 */
@Mixin(SavedDataStorage.class)
public abstract class SavedDataStorageGuardMixin {
    @WrapMethod(
            method = "encodeUnchecked(Lnet/minecraft/world/level/saveddata/SavedDataType;Lnet/minecraft/world/level/saveddata/SavedData;Lnet/minecraft/resources/RegistryOps;)Lnet/minecraft/nbt/CompoundTag;"
    )
    private <T extends SavedData> CompoundTag oalgo$guardEncodeUnchecked(
            SavedDataType<T> type,
            SavedData data,
            RegistryOps<Tag> ops,
            Operation<CompoundTag> original
    ) {
        if (!PlaytestState.active && !PlaytestConfig.PLAYTEST_ENABLED) {
            return original.call(type, data, ops);
        }
        try {
            return original.call(type, data, ops);
        } catch (Throwable t) {
            String id = "unknown";
            if (type != null) {
                try {
                    id = String.valueOf(type.id());
                } catch (Throwable ignored) {
                    PlaytestLogger.rethrowIfFatal(ignored);
                }
            }
            if (PlaytestLogger.isFatalError(t)) {
                PlaytestLogger.get().recordFatalAndFlush("autosave", id, "saved_data_encode", t);
                PlaytestLogger.rethrowIfFatal(t);
            }
            String cls = data != null ? data.getClass().getName() : "null";
            PlaytestLogger.get().progress("autosave SKIP_FAILED_ENCODE type=" + id + " class=" + cls, true);
            PlaytestLogger.get().recordFailure("autosave", id, "saved_data_encode", t);
            return null;
        }
    }

    @Inject(
            method = "tryWrite(Lnet/minecraft/world/level/saveddata/SavedDataType;Lnet/minecraft/nbt/CompoundTag;)V",
            at = @At("HEAD"),
            cancellable = true
    )
    private void oalgo$skipNullWrite(SavedDataType<?> type, CompoundTag tag, CallbackInfo ci) {
        if (tag == null && (PlaytestState.active || PlaytestConfig.PLAYTEST_ENABLED)) {
            ci.cancel();
        }
    }
}
