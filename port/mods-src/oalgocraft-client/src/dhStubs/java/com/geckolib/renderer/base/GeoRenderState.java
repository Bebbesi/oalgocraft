package com.geckolib.renderer.base;

import com.geckolib.constant.dataticket.DataTicket;

public interface GeoRenderState {
    default <D> D getGeckolibData(DataTicket<D> ticket) { throw new AssertionError(); }
}
