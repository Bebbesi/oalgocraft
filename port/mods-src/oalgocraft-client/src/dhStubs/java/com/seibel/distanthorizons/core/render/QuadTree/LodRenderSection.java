package com.seibel.distanthorizons.core.render.QuadTree;

public class LodRenderSection {
    public final long pos = 0L;
    public volatile boolean renderDataDirty = false;

    public boolean canRender() {
        return false;
    }
}
