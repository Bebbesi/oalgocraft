package dev.ryanhcode.sable.mixinterface;

public interface PlotBlockRenderStateExtension {
    BlockEntityRenderStateExtension.PlotTransform sable$getPlotBlockTransform();

    void sable$setPlotBlockTransform(BlockEntityRenderStateExtension.PlotTransform transform);
}
