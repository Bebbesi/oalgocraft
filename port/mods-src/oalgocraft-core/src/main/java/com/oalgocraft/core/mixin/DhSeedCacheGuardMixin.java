package com.oalgocraft.core.mixin;

import com.oalgocraft.core.dh.DhSeedCacheGuard;
import com.seibel.distanthorizons.core.file.fullDatafile.V2.FullDataSourceProviderV2;
import com.seibel.distanthorizons.core.file.structure.ISaveStructure;
import com.seibel.distanthorizons.core.level.IDhLevel;
import com.seibel.distanthorizons.core.wrapperInterfaces.world.ILevelWrapper;
import java.io.File;
import org.objectweb.asm.Opcodes;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Pseudo;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/**
 * Intercepts {@link FullDataSourceProviderV2} right after {@code this.saveDir} is assigned and
 * BEFORE {@code FullDataSourceV2Repo} opens {@code DistantHorizons.sqlite}, wiping stale DH
 * SQLite cache files whenever the world's seed has changed.
 */
@Pseudo
@Mixin(value = FullDataSourceProviderV2.class, remap = false)
public abstract class DhSeedCacheGuardMixin {
    private static final Logger OALGO_LOGGER = LoggerFactory.getLogger(DhSeedCacheGuardMixin.class);

    @Shadow(remap = false)
    protected File saveDir;

    @Inject(
            method = "<init>(Lcom/seibel/distanthorizons/core/level/IDhLevel;Lcom/seibel/distanthorizons/core/file/structure/ISaveStructure;Ljava/io/File;)V",
            at = @At(
                    value = "FIELD",
                    target = "Lcom/seibel/distanthorizons/core/file/fullDatafile/V2/FullDataSourceProviderV2;saveDir:Ljava/io/File;",
                    opcode = Opcodes.PUTFIELD,
                    shift = At.Shift.AFTER
            ),
            remap = false,
            require = 0
    )
    private void oalgocraft$guardDhSeedCache(
            IDhLevel level,
            ISaveStructure saveStructure,
            File saveDirOverride,
            CallbackInfo ci) {
        try {
            if (level == null || this.saveDir == null) {
                return;
            }
            ILevelWrapper wrapper = level.getLevelWrapper();
            if (wrapper == null) {
                return;
            }
            long seedHash = DhSeedCacheGuard.extractSeedHash(
                    wrapper.getWrappedMcObject(),
                    wrapper.getHashedSeed());
            DhSeedCacheGuard.ensureSeedMatches(this.saveDir, seedHash, wrapper.getDhIdentifier());
        } catch (Throwable t) {
            OALGO_LOGGER.warn("[OalgoCraft] DH seed cache guard failed (continuing normally): {}", t.toString());
        }
    }
}
