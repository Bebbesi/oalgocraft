package tschipp.carryon.common.carry;

import java.util.Optional;
import tschipp.carryon.common.scripting.CarryOnScript;

public class CarryOnData {
    public boolean isCarrying() {
        return false;
    }

    public Optional<CarryOnScript> getActiveScript() {
        return Optional.empty();
    }
}
