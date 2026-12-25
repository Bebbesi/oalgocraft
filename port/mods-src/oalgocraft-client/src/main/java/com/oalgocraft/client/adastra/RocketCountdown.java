package com.oalgocraft.client.adastra;

/** The rockets of Ad Astra. A mixin adds this interface to them. */
public interface RocketCountdown {
    /** {@return the ticks left until the launch, or -1 when no launch is running} */
    int oalgocraft$launchTicks();
}
