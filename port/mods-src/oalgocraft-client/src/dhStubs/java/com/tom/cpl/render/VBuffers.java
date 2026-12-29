package com.tom.cpl.render;

/** Compile-only stub for Custom Player Models (optional runtime mod). */
public class VBuffers {
    public static class NativeRenderType {
        public static final NativeRenderType DISABLE = new NativeRenderType();
    }

    public VertexBuffer getBuffer(NativeRenderType type) {
        return VertexBuffer.NULL;
    }

    public <E extends Enum<E>> VertexBuffer getBuffer(RenderTypes<E> types, E key) {
        return VertexBuffer.NULL;
    }
}
