package dev.ryanhcode.sable.mixinterface;

import net.minecraft.world.phys.Vec3;
import org.joml.Quaternionf;
import org.joml.Quaternionfc;

public interface BlockEntityRenderStateExtension {
    PlotTransform sable$getPlotTransform();

    void sable$setPlotTransform(PlotTransform transform);

    record PlotTransform(Quaternionfc orientation, Vec3 globalOrigin) {
        public Vec3 cameraRelativeOrigin(Vec3 cameraPos) {
            return this.globalOrigin.subtract(cameraPos);
        }

        public Quaternionf relativeCameraOrientation(Quaternionfc cameraOrientation) {
            throw new UnsupportedOperationException("stub");
        }
    }
}
