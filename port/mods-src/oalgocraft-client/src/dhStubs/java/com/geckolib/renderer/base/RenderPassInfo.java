package com.geckolib.renderer.base;

import com.mojang.blaze3d.vertex.PoseStack;

public class RenderPassInfo<R extends GeoRenderState> {
    public PoseStack poseStack() { throw new AssertionError(); }
    public R renderState() { throw new AssertionError(); }
}
