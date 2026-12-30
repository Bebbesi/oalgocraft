#include "/lib/settings.glsl"
#include "/lib/res_params.glsl"

out vec4 pos;
out vec4 gcolor;
	
out vec4 normals_and_materials;
out vec2 lightmapCoords;
flat out int isWater;

uniform sampler2D colortex4;
flat out vec3 averageSkyCol_Clouds;
flat out vec4 lightCol;

#ifdef OVERWORLD_SHADER
	flat out vec4 dailyWeatherParams0;
	flat out vec4 dailyWeatherParams1;
#endif

flat out vec3 WsunVec;
uniform mat4 dhProjection;
uniform vec3 sunPosition;
uniform vec3 moonPosition;
uniform float sunElevation;

uniform vec2 texelSize;
uniform int framemod8;

#if DOF_QUALITY == 5
	uniform int hideGUI;
	uniform int frameCounter;
	uniform float aspectRatio;
	uniform float screenBrightness;
	uniform float far;
	#include "/lib/bokeh.glsl"
#endif

uniform int framemod4_DH;
#define DH_TAA_OVERRIDE
#include "/lib/TAA_jitter.glsl"

#include "/lib/projections.glsl"

vec3 safeNormDhVsh(vec3 v) {
	return v * inversesqrt(max(dot(v, v), 1e-12));
}
                     
void main() {
	vec4 viewPos = gl_ModelViewMatrix * gl_Vertex;
	pos = viewPos;

	#ifdef PLANET_CURVATURE
		vec4 worldpos = gbufferModelViewInverse * viewPos;
		float curvature = length(worldpos.xyz) / (16.0 * 8.0);
		worldpos.y -= curvature * curvature * CURVATURE_AMOUNT;
		gl_Position = dhProjection * (gbufferModelView * worldpos);
	#else
		gl_Position = dhProjection * viewPos;
	#endif

	isWater = 0;
	if (dhMaterialId == DH_BLOCK_WATER){
		isWater = 1;
	}

	normals_and_materials = vec4(mat3(gbufferModelView) * gl_Normal, 1.0);

	gcolor = gl_Color;
	lightmapCoords = (gl_TextureMatrix[1] * gl_MultiTexCoord1).xy;

	lightCol.rgb = texelFetch(colortex4,ivec2(6,37),0).rgb;
	lightCol.a = float(sunElevation > 1e-5)*2.0 - 1.0;

	averageSkyCol_Clouds = texelFetch(colortex4,ivec2(0,37),0).rgb;

	WsunVec = vec3(0.0, 1.0, 0.0);

	#ifdef OVERWORLD_SHADER
		#ifdef Daily_Weather
			dailyWeatherParams0 = vec4(texelFetch(colortex4,ivec2(1,1),0).rgb / 1500.0, 0.0);
			dailyWeatherParams1 = vec4(texelFetch(colortex4,ivec2(2,1),0).rgb / 1500.0, 0.0);
		#else
			dailyWeatherParams0 = vec4(CloudLayer0_coverage, CloudLayer1_coverage, CloudLayer2_coverage, 0.0);
			dailyWeatherParams1 = vec4(CloudLayer0_density, CloudLayer1_density, CloudLayer2_density, 0.0);
		#endif

		vec3 sunDir = safeNormDhVsh(mat3(gbufferModelViewInverse) * sunPosition);
		vec3 moonDir = safeNormDhVsh(mat3(gbufferModelViewInverse) * moonPosition);
		vec3 WmoonVec = moonDir;
		if (dot(-moonDir, sunDir) < 0.9999) WmoonVec = -moonDir;
		WsunVec = safeNormDhVsh(mix(WmoonVec, sunDir, clamp(lightCol.a, 0.0, 1.0)));
	#endif

	#ifdef TAA_UPSCALING
		gl_Position.xy = gl_Position.xy * RENDER_SCALE + RENDER_SCALE * gl_Position.w - gl_Position.w;
	#endif
	#if defined TAA && defined DH_TAA_JITTER
		gl_Position.xy += offsets[framemod4_DH] * gl_Position.w*texelSize;
	#endif

	#if DOF_QUALITY == 5
		vec2 jitter = clamp(jitter_offsets[frameCounter % 64], -1.0, 1.0);
		jitter = rotate(radians(float(frameCounter))) * jitter;
		jitter.y *= aspectRatio;
		jitter.x *= DOF_ANAMORPHIC_RATIO;

		#if MANUAL_FOCUS == -2
			float focusMul = 0;
		#elif MANUAL_FOCUS == -1
			float focusMul = gl_Position.z + (far / 3.0) - mix(pow(512.0, screenBrightness), 512.0 * screenBrightness, 0.25);
		#else
			float focusMul = gl_Position.z + (far / 3.0) - MANUAL_FOCUS;
		#endif

		vec2 totalOffset = (jitter * JITTER_STRENGTH) * focusMul * 1e-2;
		gl_Position.xy += hideGUI >= 1 ? totalOffset : vec2(0);
	#endif
}