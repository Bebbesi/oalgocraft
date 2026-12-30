// OalgoCraft-Bliss-Vulkan — Latex Dimension NaN-Proof Particle Vertex Shader
// Guarded variant of /dimensions/all_particles.vsh preventing zero-sunPosition NaN propagation
// and black-box artifacts on nighttime goo-orb rain, splashes, and emissive particles.

#include "/lib/settings.glsl"
#include "/lib/res_params.glsl"
#include "/lib/items.glsl"

out vec4 color;
uniform sampler2D colortex4;

out vec4 lmtexcoord;

#ifdef LINES
	flat out int SELECTION_BOX;
#endif

#ifdef OVERWORLD_SHADER
	flat out vec3 averageSkyCol_Clouds;
	flat out vec4 lightCol;
	flat out vec3 WsunVec;

	flat out vec4 dailyWeatherParams0;
	flat out vec4 dailyWeatherParams1;
#endif

uniform vec3 sunPosition;
uniform float sunElevation;

uniform vec2 texelSize;
uniform int framemod8;
uniform float frameTimeCounter;
uniform ivec2 eyeBrightnessSmooth;

uniform int heldItemId;
uniform int heldItemId2;
flat out float HELD_ITEM_BRIGHTNESS;

#include "/lib/TAA_jitter.glsl"
#include "/lib/projections.glsl"

void main() {
	lmtexcoord.xy = (gl_MultiTexCoord0).xy;
	lmtexcoord.zw = clamp(gl_MultiTexCoord1.xy / 240.0, 0.0, 1.0);

	HELD_ITEM_BRIGHTNESS = 0.0;

	#ifdef Hand_Held_lights
		if (heldItemId > 999 || heldItemId2 > 999) HELD_ITEM_BRIGHTNESS = 0.9;
	#endif

	gl_Position = ftransform();

	#ifdef TAA_UPSCALING
		gl_Position.xy = (gl_Position.xy + gl_Position.w) * RENDER_SCALE - gl_Position.w;
	#endif
	#ifdef TAA
		gl_Position.xy += offsets[framemod8] * gl_Position.w * texelSize;
	#endif

	color = gl_Color;

	#ifdef OVERWORLD_SHADER
		vec3 fetchedLight = texelFetch(colortex4, ivec2(6, 37), 0).rgb;
		if (any(isnan(fetchedLight)) || any(isinf(fetchedLight))) fetchedLight = vec3(1.0);
		lightCol.rgb = max(fetchedLight, vec3(0.0));
		lightCol.a = float(sunElevation > 1e-5) * 2.0 - 1.0;

		vec3 fetchedSky = texelFetch(colortex4, ivec2(0, 37), 0).rgb;
		if (any(isnan(fetchedSky)) || any(isinf(fetchedSky))) fetchedSky = vec3(0.5);
		averageSkyCol_Clouds = max(fetchedSky, vec3(0.0));

		// Guard against zero-length sunPosition during dimension entry or midnight transition
		vec3 rawSun = mat3(gbufferModelViewInverse) * sunPosition;
		float rawSunLen2 = dot(rawSun, rawSun);
		vec3 safeSun = rawSunLen2 > 1e-10 ? rawSun * inversesqrt(max(rawSunLen2, 1e-10)) : vec3(0.0, 1.0, 0.0);
		WsunVec = lightCol.a * safeSun;

		#ifdef Daily_Weather
			dailyWeatherParams0 = max(vec4(texelFetch(colortex4, ivec2(1, 1), 0).rgb / 1500.0, 0.0), vec4(0.0));
			dailyWeatherParams1 = max(vec4(texelFetch(colortex4, ivec2(2, 1), 0).rgb / 1500.0, 0.0), vec4(0.0));
		#else
			dailyWeatherParams0 = vec4(CloudLayer0_coverage, CloudLayer1_coverage, CloudLayer2_coverage, 0.0);
			dailyWeatherParams1 = vec4(CloudLayer0_density, CloudLayer1_density, CloudLayer2_density, 0.0);
		#endif
	#endif
}
