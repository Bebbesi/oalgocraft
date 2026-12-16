#include "/lib/settings.glsl"
#include "/lib/util.glsl"
#include "/lib/projections.glsl"

out vec2 texcoord;

#ifdef OVERWORLD_SHADER
	uniform vec3 sunPosition;
	uniform sampler2D colortex4;
	uniform sampler2D depthtex0;
	#ifdef DISTANT_HORIZONS
		uniform sampler2D dhDepthTex0;
	#endif
	uniform int isEyeInWater;
	uniform int worldTime;
	uniform int worldDay;
	uniform float rainStrength;
	uniform sampler2D noisetex;

	flat out vec3 WsunVec;
	flat out vec4 dailyWeatherParams0;
	flat out vec4 dailyWeatherParams1;
	flat out vec2 flatSunPos;
	flat out float flatSunVis;

	#if defined LENS_FLARE && defined VOLUMETRIC_CLOUDS && (defined CloudLayer0 || defined CloudLayer1 || defined CloudLayer2)
		#define CLOUDSHADOWSONLY
		#include "/lib/volumetricClouds.glsl"

		float cloudSunVis(vec3 playerPos, vec3 sunDir){
			float density = 0.0;
			float absSunY = max(abs(sunDir.y), 0.01);
			#ifdef CloudLayer0
				vec3 pos0 = playerPos + sunDir / absSunY * max((CloudLayer0_height + 50.0) - playerPos.y, 0.0);
				density += getCloudShape(SMALLCUMULUS_LAYER, 0, pos0, CloudLayer0_height, CloudLayer0_height + 100.0) * dailyWeatherParams1.x;
			#endif
			#ifdef CloudLayer1
				vec3 pos1 = playerPos + sunDir / absSunY * max((CloudLayer1_height + 100.0) - playerPos.y, 0.0);
				density += getCloudShape(LARGECUMULUS_LAYER, 0, pos1, CloudLayer1_height, CloudLayer1_height + 200.0) * dailyWeatherParams1.y;
			#endif
			#ifdef CloudLayer2
				vec3 pos2 = playerPos + sunDir / absSunY * max((CloudLayer2_height + 2.5) - playerPos.y, 0.0);
				density += getCloudShape(ALTOSTRATUS_LAYER, 0, pos2, CloudLayer2_height, CloudLayer2_height + 5.0) * dailyWeatherParams1.z;
			#endif
			return clamp(1.0 - density * 32.0, 0.0, 1.0);
		}
	#endif
#endif

//////////////////////////////VOID MAIN//////////////////////////////
//////////////////////////////VOID MAIN//////////////////////////////
//////////////////////////////VOID MAIN//////////////////////////////
//////////////////////////////VOID MAIN//////////////////////////////
//////////////////////////////VOID MAIN//////////////////////////////

void main() {
	gl_Position = ftransform();
	texcoord = gl_MultiTexCoord0.xy;

	#ifdef OVERWORLD_SHADER
		WsunVec = normalize(mat3(gbufferModelViewInverse) * sunPosition);

		#ifdef Daily_Weather
			dailyWeatherParams0 = vec4(texelFetch(colortex4,ivec2(1,1),0).rgb / 1500.0, 0.0);
			dailyWeatherParams1 = vec4(texelFetch(colortex4,ivec2(2,1),0).rgb / 1500.0, 0.0);
		#else
			dailyWeatherParams0 = vec4(CloudLayer0_coverage, CloudLayer1_coverage, CloudLayer2_coverage, 0.0);
			dailyWeatherParams1 = vec4(CloudLayer0_density, CloudLayer1_density, CloudLayer2_density, 0.0);
		#endif

		flatSunPos = vec2(0.0);
		flatSunVis = 0.0;
		#ifdef LENS_FLARE
			vec3 sunView = (gbufferModelView * vec4(WsunVec, 0.0)).xyz;
			if(isEyeInWater == 0 && WsunVec.y > 0.0 && sunView.z < 0.0){
				vec3 sunNDC = toNDC3(WsunVec);
				vec2 sunPos = sunNDC.xy * 0.5 + 0.5;
				float screenVis = smoothstep(0.5, 0.45, abs(sunPos.x - 0.5)) * smoothstep(0.5, 0.45, abs(sunPos.y - 0.5));
				if(screenVis > 1e-4){
					float depthVis = step(1.0, textureLod(depthtex0, sunPos, 0.0).x);
					#ifdef DISTANT_HORIZONS
						depthVis *= step(1.0, textureLod(dhDepthTex0, sunPos, 0.0).x);
					#endif
					float cloudVis = 1.0;
					#if defined VOLUMETRIC_CLOUDS && (defined CloudLayer0 || defined CloudLayer1 || defined CloudLayer2)
						if(depthVis > 1e-4) cloudVis = cloudSunVis(cameraPosition, WsunVec);
					#endif
					flatSunPos = sunPos;
					flatSunVis = screenVis * depthVis * cloudVis;
				}
			}
		#endif
	#endif
}
