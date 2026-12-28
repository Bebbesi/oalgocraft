package com.oalgocraft.client.sable;

/**
 * Duck interface implemented by Sable's {@code ClientSubLevel} and {@code PlotSectionMesh$Snapshot}
 * to propagate main-world ambient block light (torches, lanterns, glowstone, etc.) onto sublevels.
 */
public interface SableBlockLightHolder {
    int oalgo$getWorldBlockLight();

    void oalgo$setWorldBlockLight(int blockLight);
}
