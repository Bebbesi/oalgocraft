// OalgoCraft-Bliss-Vulkan — Latex Dimension Translucent Vertex Shader
// Extends /dimensions/all_translucent.vsh with Vulkan SPIR-V safe math and entity vertex-alpha
// preservation (#ifdef ENTITIES) so FbxGooHaloLayer, GooDripRibbonRenderer, GooCoatingRenderLayer,
// and Wave 2 translucent entities smoothly modulate vertex opacity without affecting terrain AO.

#include "/lib/settings.glsl"
#include "/lib/res_params.glsl"
#include "/lib/bokeh.glsl"
#include "/lib/items.glsl"

uniform float frameTimeCounter;
#include "/lib/Shadow_Params.glsl"

/*
!! DO NOT REMOVE !!
This code is from Chocapic13' shaders
Read the terms of modification and sharing before changing something below please !
!! DO NOT REMOVE !!
*/

out vec4 lmtexcoord;
out vec4 color;

uniform sampler2D colortex4;
uniform sampler2D noisetex;

#ifdef OVERWORLD_SHADER
	flat out vec3 averageSkyCol_Clouds;
	flat out vec4 lightCol;
	flat out vec3 WsunVec;

	flat out vec4 dailyWeatherParams0;
	flat out vec4 dailyWeatherParams1;
#endif

out vec4 normalMat;
out vec3 binormal;
out vec4 tangent;
out vec3 flatnormal;

#ifdef LARGE_WAVE_DISPLACEMENT
	out vec3 shitnormal;
#endif

out vec3 viewVector;

uniform int entityId;
#if defined ENTITIES && defined IS_IRIS
	flat out int NAMETAG;
#endif

attribute vec4 at_tangent;
attribute vec4 mc_Entity;

uniform vec3 sunPosition;
uniform vec3 moonPosition;
uniform float sunElevation;

uniform int frameCounter;
uniform float aspectRatio;
uniform float viewHeight;
uniform float viewWidth;
uniform int hideGUI;
uniform float screenBrightness;

uniform int heldItemId;
uniform int heldItemId2;
flat out float HELD_ITEM_BRIGHTNESS;

uniform vec2 texelSize;
uniform int framemod8;
#include "/lib/TAA_jitter.glsl"

#include "/lib/projections.glsl"

float getWave(vec3 pos, float range) {
	float w = max(1.0 - texture2D(noisetex, (pos.xz + frameTimeCounter * WATER_WAVE_SPEED) / 150.0).b, 0.0);
	return (w * w) * WATER_WAVE_STRENGTH / max(range, 1e-4);
}

vec3 getWaveNormal(vec3 posxz, float range) {
	float deltaPos = 0.5;
	vec3 coord = posxz;

	float h0 = getWave(coord, range);
	float h1 = getWave(coord - vec3(deltaPos, 0.0, 0.0), range);
	float h3 = getWave(coord - vec3(0.0, 0.0, deltaPos), range);

	float xDelta = (h1 - h0) / deltaPos * 1.5;
	float yDelta = (h3 - h0) / deltaPos * 1.5;
	float dxy = xDelta + yDelta;

	vec3 rawWave = vec3(xDelta, yDelta, 1.0 - dxy * dxy);
	float wLen = length(rawWave);
	return wLen > 1e-6 ? rawWave / wLen : vec3(0.0, 0.0, 1.0);
}

//////////////////////////////VOID MAIN//////////////////////////////
//////////////////////////////VOID MAIN//////////////////////////////
//////////////////////////////VOID MAIN//////////////////////////////
//////////////////////////////VOID MAIN//////////////////////////////
//////////////////////////////VOID MAIN//////////////////////////////

void main() {
	lmtexcoord.xy = (gl_TextureMatrix[0] * gl_MultiTexCoord0).xy;
	vec2 lmcoord = gl_MultiTexCoord1.xy / 240.0;
	lmtexcoord.zw = lmcoord;

	vec3 position = mat3(gl_ModelViewMatrix) * vec3(gl_Vertex) + gl_ModelViewMatrix[3].xyz;

	#ifdef LARGE_WAVE_DISPLACEMENT
		if (mc_Entity.x == 8.0) {
			vec3 displacedPos = toWorldSpaceCamera(position);
			#ifdef DISTANT_HORIZONS
				float rDist = length(displacedPos - cameraPosition) / max(min(far, 256.0), 1.0);
			#else
				float rDist = length(displacedPos - cameraPosition) / 256.0;
			#endif
			float range = min(1.0 + rDist * rDist, 256.0);

			displacedPos.y -= (1.0 - getWave(displacedPos, range)) * 0.5 - 0.2;
			shitnormal = getWaveNormal(displacedPos, range);
			position = mat3(gbufferModelView) * (displacedPos - cameraPosition) + gbufferModelView[3].xyz;
		}
	#endif

	vec3 worldpos = toWorldSpace(position);
	#ifdef PLANET_CURVATURE
		float curvature = length(worldpos) / (16.0 * 8.0);
		worldpos.y -= curvature * curvature * CURVATURE_AMOUNT;
	#endif

	position = mat3(gbufferModelView) * worldpos + gbufferModelView[3].xyz;

	gl_Position = toClipSpace4alt(position);

	HELD_ITEM_BRIGHTNESS = 0.0;

	#ifdef Hand_Held_lights
		if (heldItemId > 999 || heldItemId2 > 999) HELD_ITEM_BRIGHTNESS = 0.9;
	#endif

	// 1.0 = water mask
	// 0.9 = entity mask
	// 0.8 = reflective entities
	// 0.7 = glass
	// 0.6 = slime & honey
	// 0.5 = ice
	// 0.4 = nether portal
	float mat = 0.0;

	if (mc_Entity.x == 8.0) {
		mat = 1.0;
	}

	#if defined ENTITIES || defined BLOCKENTITIES
		mat = 0.9;
		if (entityId == 1803) mat = 0.8;
	#endif

	if (mc_Entity.x >= 301 && mc_Entity.x <= 317) mat = 0.7;
	if (mc_Entity.x == 318 || mc_Entity.x == 319) mat = 0.6;
	if (mc_Entity.x == 320) mat = 0.5;
	if (mc_Entity.x == 321) mat = 0.4;

	#if defined ENTITIES && defined IS_IRIS
		NAMETAG = 0;
		if (entityId == 1600) NAMETAG = 1;
	#endif

	vec3 rawNormal = gl_NormalMatrix * gl_Normal;
	float rawNormalLen = length(rawNormal);
	vec3 safeN = rawNormalLen > 1e-6 ? rawNormal / rawNormalLen : vec3(0.0, 1.0, 0.0);

	vec3 rawTan = gl_NormalMatrix * at_tangent.rgb;
	float rawTanLen = length(rawTan);
	vec3 safeT = rawTanLen > 1e-6 ? rawTan / rawTanLen : normalize(abs(safeN.y) < 0.99 ? cross(vec3(0.0, 1.0, 0.0), safeN) : cross(vec3(1.0, 0.0, 0.0), safeN));
	float safeTanW = abs(at_tangent.w) > 0.1 ? sign(at_tangent.w) : 1.0;

	tangent = vec4(safeT, safeTanW);
	normalMat = vec4(safeN, mat);

	vec3 rawB = cross(safeT, safeN) * safeTanW;
	float rawBLen = length(rawB);
	binormal = rawBLen > 1e-6 ? rawB / rawBLen : normalize(abs(safeN.y) < 0.99 ? cross(safeN, vec3(0.0, 1.0, 0.0)) : cross(safeN, vec3(1.0, 0.0, 0.0)));

	mat3 tbnMatrix = mat3(safeT.x, binormal.x, safeN.x,
						  safeT.y, binormal.y, safeN.y,
						  safeT.z, binormal.z, safeN.z);

	flatnormal = safeN;

	vec3 rawViewVec = tbnMatrix * position.xyz;
	float rawViewLen = length(rawViewVec);
	viewVector = rawViewLen > 1e-6 ? rawViewVec / rawViewLen : vec3(0.0, 0.0, -1.0);

	#ifdef ENTITIES
		color = vec4(gl_Color.rgb, clamp(gl_Color.a, 0.0, 1.0));
	#else
		color = vec4(gl_Color.rgb, 1.0);
	#endif

	#ifdef OVERWORLD_SHADER
		lightCol.rgb = texelFetch(colortex4, ivec2(6, 37), 0).rgb;
		lightCol.a = float(sunElevation > 1e-5) * 2.0 - 1.0;

		averageSkyCol_Clouds = texelFetch(colortex4, ivec2(0, 37), 0).rgb;

		WsunVec = normalize(mat3(gbufferModelViewInverse) * sunPosition);
		vec3 moonVec = normalize(mat3(gbufferModelViewInverse) * moonPosition);
		vec3 WmoonVec = moonVec;
		if (dot(-moonVec, WsunVec) < 0.9999) WmoonVec = -moonVec;

		WsunVec = mix(WmoonVec, WsunVec, clamp(lightCol.a, 0.0, 1.0));

		#ifdef Daily_Weather
			dailyWeatherParams0 = vec4(texelFetch(colortex4, ivec2(1, 1), 0).rgb / 1500.0, 0.0);
			dailyWeatherParams1 = vec4(texelFetch(colortex4, ivec2(2, 1), 0).rgb / 1500.0, 0.0);
		#else
			dailyWeatherParams0 = vec4(CloudLayer0_coverage, CloudLayer1_coverage, CloudLayer2_coverage, 0.0);
			dailyWeatherParams1 = vec4(CloudLayer0_density, CloudLayer1_density, CloudLayer2_density, 0.0);
		#endif
	#endif

	#ifdef TAA_UPSCALING
		gl_Position.xy = gl_Position.xy * RENDER_SCALE + RENDER_SCALE * gl_Position.w - gl_Position.w;
	#endif
	#ifdef TAA
		#if defined ENTITIES && defined IS_IRIS
			if (entityId != 1600) gl_Position.xy += offsets[framemod8] * gl_Position.w * texelSize;
		#else
			gl_Position.xy += offsets[framemod8] * gl_Position.w * texelSize;
		#endif
	#endif

	#if DOF_QUALITY == 5
		vec2 jitter = clamp(jitter_offsets[frameCounter % 64], -1.0, 1.0);
		jitter = rotate(radians(float(frameCounter))) * jitter;
		jitter.y *= aspectRatio;
		jitter.x *= DOF_ANAMORPHIC_RATIO;

		#if MANUAL_FOCUS == -2
			float focusMul = 0.0;
		#elif MANUAL_FOCUS == -1
			float focusMul = gl_Position.z - mix(pow(512.0, clamp(screenBrightness, 0.0, 1.0)), 512.0 * screenBrightness, 0.25);
		#else
			float focusMul = gl_Position.z - MANUAL_FOCUS;
		#endif

		vec2 totalOffset = (jitter * JITTER_STRENGTH) * focusMul * 1e-2;
		gl_Position.xy += hideGUI >= 1 ? totalOffset : vec2(0.0);
	#endif
}
