package dev.ryanhcode.sable.api.physics;

import org.joml.Quaterniondc;
import org.joml.Vector3dc;

public interface PhysicsPipeline {
    void teleport(PhysicsPipelineBody body, Vector3dc position, Quaterniondc orientation);

    void resetVelocity(PhysicsPipelineBody body);

    void wakeUp(PhysicsPipelineBody body);
}
