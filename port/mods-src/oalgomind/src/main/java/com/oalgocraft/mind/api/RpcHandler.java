package com.oalgocraft.mind.api;

import com.google.gson.JsonObject;

/**
 * Handler for a single JSON-RPC / HTTP / NDJSON method in OalgoMind.
 */
@FunctionalInterface
public interface RpcHandler {
    JsonObject handle(JsonObject params) throws Exception;
}
