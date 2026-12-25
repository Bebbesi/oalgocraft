package com.oalgocraft.mind;

import com.google.gson.JsonObject;
import com.oalgocraft.mind.api.JsonUtil;
import com.oalgocraft.mind.api.MindContext;
import com.oalgocraft.mind.api.MindEvent;
import com.oalgocraft.mind.api.MovementGoal;
import java.util.ArrayList;
import java.util.List;
import org.junit.jupiter.api.Assertions;
import org.junit.jupiter.api.Test;

class ApiContractsTest {
    @Test
    void mindContextRegistersRpcAndEvents() {
        MindContext ctx = MindContext.get();
        ctx.resetForTests();
        List<String> topics = new ArrayList<>();
        ctx.setEventSink((topic, severity, data) -> topics.add(topic + ":" + severity));
        ctx.registerRpc("echo", params -> JsonUtil.ok("echo", params));

        Assertions.assertTrue(ctx.listRpcMethods().contains("echo"));
        JsonObject in = new JsonObject();
        in.addProperty("msg", "hi");
        JsonObject out = Assertions.assertDoesNotThrow(() -> ctx.getRpc("echo").orElseThrow().handle(in));
        Assertions.assertTrue(out.get("ok").getAsBoolean());
        ctx.publish("test", "INFO", in);
        Assertions.assertEquals(List.of("test:INFO"), topics);

        MindEvent ev = new MindEvent(1L, 123L, "chat", "INFO", in);
        Assertions.assertEquals(1L, ev.toJson().get("seq").getAsLong());

        MovementGoal g = MovementGoal.fromJson(MovementGoal.of(10, 64, -5).toJson());
        Assertions.assertEquals(10.0, g.x());
        Assertions.assertEquals(64.0, g.y());
        Assertions.assertEquals(-5.0, g.z());
    }
}
