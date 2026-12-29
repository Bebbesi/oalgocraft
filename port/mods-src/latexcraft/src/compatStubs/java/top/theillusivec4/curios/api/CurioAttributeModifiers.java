package top.theillusivec4.curios.api;

import java.util.List;
import net.minecraft.core.Holder;
import net.minecraft.world.entity.ai.attributes.Attribute;
import net.minecraft.world.entity.ai.attributes.AttributeModifier;

public record CurioAttributeModifiers(List<Object> modifiers, boolean showInTooltip) {
    public static final CurioAttributeModifiers EMPTY = new CurioAttributeModifiers(List.of(), true);

    public static Builder builder() {
        return new Builder();
    }

    public static class Builder {
        public Builder addModifier(Holder<Attribute> attribute, AttributeModifier modifier, String... slots) {
            return this;
        }

        public CurioAttributeModifiers build() {
            return EMPTY;
        }
    }
}
