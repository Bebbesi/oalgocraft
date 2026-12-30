#include "/lib/settings.glsl"
#include "/lib/res_params.glsl"
#include "/lib/tonemaps.glsl"
#include "/lib/projections.glsl"
#include "/lib/util.glsl"
#include "/lib/dither.glsl"

uniform vec2 texelSize;
// uniform int moonPhase;
uniform float frameTimeCounter;

const bool shadowHardwareFiltering = true;
uniform sampler2DShadow shadow;

uniform sampler2D depthtex0;
uniform sampler2D depthtex1;
#ifdef DISTANT_HORIZONS
	uniform sampler2D dhDepthTex;
	uniform sampler2D dhDepthTex1;
#endif

uniform sampler2D colortex4;
uniform sampler2D colortex5;
uniform sampler2D colortex12;

#include "/lib/sky_gradient.glsl"
#include "/lib/waterBump.glsl"
#include "/lib/Shadow_Params.glsl"

in vec4 pos;
in vec4 gcolor;
in vec4 normals_and_materials;
in vec2 lightmapCoords;
flat in int isWater;

// uniform float far;

// uniform sampler2D colortex4;
flat in vec3 averageSkyCol_Clouds;
flat in vec4 lightCol;
flat in vec3 WsunVec;

#include "/lib/DistantHorizons_projections.glsl"

uniform float near;
float invLinZ (float lindepth){
	return -((2.0*near/lindepth)-far-near)/(far-near);
}

float ld(float dist) {
	return (2.0 * near) / (far + near - dist * (far - near));
}

float linearizeDepthFast(const in float depth, const in float near, const in float far) {
	return (near * far) / (depth * (near - far) + far);
}

uniform int isEyeInWater;
uniform float rainStrength;

#ifdef OVERWORLD_SHADER
	uniform int worldTime;
	uniform int worldDay;

	flat in vec4 dailyWeatherParams0;
	flat in vec4 dailyWeatherParams1;

	#define CLOUDSHADOWSONLY
	#include "/lib/volumetricClouds.glsl"
#endif

float GGX(vec3 n, vec3 v, vec3 l, float r, float aaVariance, float f0) {
	r = max(r * r + aaVariance, 0.0001);

	vec3 h = safeNormalize(l + v);
	float dotLH = clamp(dot(h, l), 0.0, 1.0);
	float dotNH = clamp(dot(n, h), 0.0, 1.0);
	float dotNL = clamp(dot(n, l), 0.0, 1.0);

	float denom = dotNH * (r - 1.0) + 1.0;
	denom = max(3.141592653589793 * denom * denom, 1e-6);
	float D = r / denom;

	float F = f0 + (1.0 - f0) * exp2((-5.55473 * dotLH - 6.98316) * dotLH);
	float k2 = 0.25 * r;

	return dotNL * D * F / max(dotLH * dotLH * (1.0 - k2) + k2, 1e-6);
}

float dhShlickFresnel(float XdotN) {
	float shlickFresnel = clamp(1.0 + XdotN, 0.0, 1.0);
	const float curves = 0.0183156389;     // exp(-4.0) for roughness = 0.0
	const float brightness = 0.0497870684; // exp(-3.0) for roughness = 0.0
	shlickFresnel = pow(max(1.0 - pow(max(1.0 - shlickFresnel, 0.0), mix(1.0, 1.9, curves)), 0.0), mix(5.0, 2.6, curves));
	return mix(0.0, mix(1.0, 0.065, brightness), clamp(shlickFresnel, 0.0, 1.0));
}

uniform int framemod8;
#include "/lib/TAA_jitter.glsl"

vec3 rayTrace(vec3 dir, vec3 position,float dither, float fresnel, bool inwater){

	float quality = mix(5.0,SSR_STEPS,fresnel);
	vec3 clipPosition = DH_toClipSpace3(position);
	float rayLength = ((position.z + dir.z * dhFarPlane*sqrt(3.0)) > -dhNearPlane)
					?(-dhNearPlane - position.z) / (abs(dir.z) > 1e-5 ? dir.z : -1e-5)
					:dhFarPlane*sqrt(3.0);
	vec3 direction = safeNormalize(DH_toClipSpace3(position+dir*rayLength)-clipPosition);  //convert to clip space
	direction.xy = safeNormalize(direction.xy);

	//get at which length the ray intersects with the edge of the screen
	vec3 safeDir = vec3(
		abs(direction.x) > 1e-6 ? direction.x : (direction.x < 0.0 ? -1e-6 : 1e-6),
		abs(direction.y) > 1e-6 ? direction.y : (direction.y < 0.0 ? -1e-6 : 1e-6),
		abs(direction.z) > 1e-6 ? direction.z : (direction.z < 0.0 ? -1e-6 : 1e-6)
	);
	vec3 maxLengths = (step(0.,direction)-clipPosition) / safeDir;
	float mult = min(min(maxLengths.x,maxLengths.y),maxLengths.z);

	vec3 stepv = direction * mult / quality * vec3(RENDER_SCALE,1.0);

	vec3 spos = clipPosition*vec3(RENDER_SCALE,1.0) + stepv*dither;
	float minZ = clipPosition.z;
	float maxZ = spos.z+stepv.z*0.5;

	spos.xy += offsets[framemod8]*texelSize*0.5/RENDER_SCALE;

	for (int i = 0; i <= int(quality); i++) {
		if (any(lessThan(spos.xy, vec2(0.0))) || any(greaterThan(spos.xy, RENDER_SCALE))) break;

		ivec2 depthCoord = clamp(ivec2(spos.xy / texelSize), ivec2(0), textureSize(colortex12, 0) - 1);
		float rawDepth = texelFetch(colortex12, depthCoord, 0).a;
		if (rawDepth > 0.0) {
			float sp = DH_inv_ld(max(sqrt(rawDepth / 65000.0), 1e-6)) * 0.5 + 0.5;
			if(sp < max(minZ,maxZ) && sp > min(minZ,maxZ)) return vec3(spos.xy/RENDER_SCALE,sp);
		}
		spos += stepv;

		//small bias
		minZ = maxZ-0.00005/max(DH_ld(clamp(spos.z, 0.0, 1.0) * 2.0 - 1.0), 1e-6);

		maxZ += stepv.z;
	}
	return vec3(1.1);
}

vec3 applyBump(mat3 tbnMatrix, vec3 bump, float puddle_values){
	float bumpmult = puddle_values;
	bump = bump * vec3(bumpmult, bumpmult, bumpmult) + vec3(0.0f, 0.0f, 1.0f - bumpmult);
	return normalize(bump*tbnMatrix);
}

#define FORWARD_SPECULAR
#define FORWARD_ENVIORNMENT_REFLECTION
#define FORWARD_BACKGROUND_REFLECTION
#define FORWARD_ROUGH_REFLECTION

/* RENDERTARGETS:2,7 */
void main() {
	if (gl_FragCoord.x * texelSize.x < 1.0  && gl_FragCoord.y * texelSize.y < 1.0 ) {

		bool iswater = isWater > 0;

		vec3 viewPos = pos.xyz;
		vec3 playerPos = toWorldSpace(viewPos);

		#ifdef DH_OVERDRAW_PREVENTION
			#if OVERDRAW_MAX_DISTANCE == 0
				float maxOverdrawDistance = far;
			#else
				float maxOverdrawDistance = OVERDRAW_MAX_DISTANCE;
			#endif

			float overdrawCutoff = clamp(far - 64.0, 16.0, maxOverdrawDistance);
			if (dot(playerPos, playerPos) < overdrawCutoff * overdrawCutoff || texture2D(depthtex0, gl_FragCoord.xy * texelSize).x < 1.0) {
				discard;
				return;
			}
		#endif

		float material = 0.7;
		if(iswater) material = 1.0;

		vec3 normals = safeNormalize(normals_and_materials.xyz);
		if (!gl_FrontFacing) normals = -normals;

		vec3 worldSpaceNormals = safeNormalize(mat3(gbufferModelViewInverse) * normals);

		vec3 waterNormals = worldSpaceNormals;

		if(iswater && abs(worldSpaceNormals.y) > 0.1){
			vec3 waterPos = (playerPos + cameraPosition).xzy;

			vec3 bump = safeNormalize(getWaveNormal(waterPos, playerPos, true));

			float bumpmult = WATER_WAVE_STRENGTH + 0.5 * rainStrength;

			bump = bump * bumpmult + vec3(0.0, 0.0, 1.0 - bumpmult);

			float waterSignY = worldSpaceNormals.y >= 0.0 ? 1.0 : -1.0;
			waterNormals = safeNormalize(vec3(bump.x, waterSignY * bump.z, bump.y));
		}

		vec3 dhDndu = dFdx(waterNormals);
		vec3 dhDndv = dFdy(waterNormals);
		float waterSpecAa = iswater ? clamp((dot(dhDndu, dhDndu) + dot(dhDndv, dhDndv)) * 0.18, 0.0, 0.04) : 0.0;
		if (any(isnan(dhDndu)) || any(isinf(dhDndu)) || any(isnan(dhDndv)) || any(isinf(dhDndv))) waterSpecAa = 0.0;

		normals = safeNormalize(worldToView(waterNormals));

		gl_FragData[0] = gcolor;
		// float UnchangedAlpha = gl_FragData[0].a;
    
		vec3 Albedo = toLinear(gl_FragData[0].rgb);

		if(iswater){
			#ifdef Vanilla_like_water
				Albedo *= sqrt(max(luma(Albedo), 0.0));
			#else
				Albedo = vec3(0.0);
				gl_FragData[0].a = 1.0/255.0;
			#endif
		}

		#ifdef WhiteWorld
			gl_FragData[0].rgb = vec3(0.5);
			gl_FragData[0].a = 1.0;
		#endif

		// diffuse
		vec3 Indirect_lighting = vec3(0.0);
		// vec3 MinimumLightColor = vec3(1.0);
		vec3 Direct_lighting = vec3(0.0);

		#ifdef OVERWORLD_SHADER
			vec3 DirectLightColor = lightCol.rgb/2400.0;

			float NdotL = clamp(dot(worldSpaceNormals, WsunVec),0.0,1.0); 
			NdotL = clamp((-15 + NdotL*255.0) / 240.0  ,0.0,1.0);

			float Shadows = 1.0;

			#ifdef DISTANT_HORIZONS_SHADOWMAP
				vec3 feetPlayerPos_shadow = toWorldSpace(pos.xyz);

				vec3 projectedShadowPosition = toShadowSpaceProjected(feetPlayerPos_shadow);

				//apply distortion
				#ifdef DISTORT_SHADOWMAP
					float distortFactor = calcDistort(projectedShadowPosition.xy);
					projectedShadowPosition.xy *= distortFactor;
				#else
					float distortFactor = 1.0;
				#endif

				float smallbias = -0.0035;

 				bool ShadowBounds = abs(projectedShadowPosition.x) < 1.0-1.5/shadowMapResolution && abs(projectedShadowPosition.y) < 1.0-1.5/shadowMapResolution && abs(projectedShadowPosition.z) < 6.0;

				if(ShadowBounds){
					Shadows = 0.0;
					projectedShadowPosition = projectedShadowPosition * vec3(0.5,0.5,0.5/6.0) + vec3(0.5);

					#ifdef LPV_SHADOWS
						projectedShadowPosition.xy *= 0.8;
					#endif

					Shadows = shadow2D(shadow, projectedShadowPosition + vec3(0.0,0.0, smallbias)).x;
				}
			#endif

			if (NdotL > 0.0) {
				Shadows *= GetCloudShadow(playerPos + cameraPosition, WsunVec);
			}

    			Direct_lighting = DirectLightColor * NdotL * Shadows;

    			vec3 AmbientLightColor = averageSkyCol_Clouds/900.0 ;

			vec3 ambientcoefs = worldSpaceNormals.xyz / max(dot(abs(worldSpaceNormals.xyz), vec3(1.0)), 1e-6);
			float SkylightDir = ambientcoefs.y * 1.5;

			float skylight = max(pow(max(worldSpaceNormals.y * 0.5 + 0.5, 1e-6), 0.1) + SkylightDir, 0.2);
			AmbientLightColor *= skylight;
		#endif

		#ifndef OVERWORLD_SHADER
			vec3 AmbientLightColor = vec3(0.5);
		#endif

		Indirect_lighting = AmbientLightColor;

		vec3 FinalColor = (Indirect_lighting + Direct_lighting) * Albedo;

		// specular (aligned with /lib/specular.glsl for seamless vanilla-to-DH water transition)
		#ifdef FORWARD_SPECULAR
			vec3 diffusePremul = FinalColor * gl_FragData[0].a;
			vec3 Reflections_Final = diffusePremul;
			vec4 Reflections = vec4(0.0);
			vec3 BackgroundReflection = diffusePremul;
			vec3 SunReflection = vec3(0.0);

			float roughness = 0.0;
			float f0 = 0.02;

			vec3 worldViewDir = safeNormalize(playerPos);
			vec3 worldReflected = safeNormalize(reflect(worldViewDir, waterNormals));
			vec3 reflectedVector = safeNormalize(worldToView(worldReflected));
			float normalDotEye = dot(waterNormals, worldViewDir);

			float shlickFresnel = dhShlickFresnel(normalDotEye);

			#ifdef SNELLS_WINDOW
				if(isEyeInWater == 1 && iswater) {
					shlickFresnel = mix(shlickFresnel, 1.0, min(max(0.98 - (1.0 - shlickFresnel), 0.0) / (1.0 - 0.98), 1.0));
				}
			#endif

			float fresnel = f0 + (1.0 - f0) * shlickFresnel;

			#ifdef OVERWORLD_SHADER
				float skyLm = clamp(lightmapCoords.y * 1.05, 0.0, 1.0);
				float skyReflT = clamp((skyLm - 0.6) * 2.5, 0.0, 1.0);
				float skyReflMask = skyReflT * skyReflT;
			#else
				float skyReflMask = 1.0;
			#endif

			#if defined FORWARD_ENVIORNMENT_REFLECTION && defined DH_SCREENSPACE_REFLECTIONS && defined DH_AMBIENT_OCCLUSION
				vec3 rtPos = rayTrace(reflectedVector, viewPos, interleaved_gradientNoise_temporal(), shlickFresnel, false);
				if (rtPos.z < 1.0){
					vec3 previousPosition = toPreviousPos(DH_toScreenSpace(rtPos));
					previousPosition.xy = projMAD(dhPreviousProjection, previousPosition).xy / max(-previousPosition.z, 1e-5) * 0.5 + 0.5;
					previousPosition.xy = clamp(previousPosition.xy, 0.0, 1.0);
					Reflections.a = 1.0;
					Reflections.rgb = texture2D(colortex5, previousPosition.xy).rgb;
				}
			#endif

			#ifdef FORWARD_BACKGROUND_REFLECTION
				BackgroundReflection = skyCloudsFromTex(worldReflected, colortex4).rgb / 1200.0;
				if (isEyeInWater == 1) {
					BackgroundReflection *= exp(-vec3(Water_Absorb_R, Water_Absorb_G, Water_Absorb_B) * 15.0) * 2.0;
				}
			#endif

			#ifdef OVERWORLD_SHADER
			#ifdef WATER_SUN_SPECULAR
				if (max(max(DirectLightColor.r, DirectLightColor.g), DirectLightColor.b) > 1e-6 && dot(waterNormals, WsunVec) > 0.0) {
					SunReflection = Sun_specular_Strength * (DirectLightColor * Shadows) * GGX(waterNormals, -worldViewDir, WsunVec, roughness, waterSpecAa, f0);
				}
			#endif
			#endif

			vec3 envReflection = mix(diffusePremul, BackgroundReflection, skyReflMask);
			envReflection = mix(envReflection, Reflections.rgb, Reflections.a);
			Reflections_Final = mix(diffusePremul, envReflection, fresnel);
			Reflections_Final += SunReflection;

			gl_FragData[0].a = gl_FragData[0].a + (1.0 - gl_FragData[0].a) * fresnel;
	
			gl_FragData[0].rgb = clamp(Reflections_Final / max(gl_FragData[0].a, 1e-4) * 0.1, 0.0, 65000.0);

			if (any(isnan(gl_FragData[0])) || any(isinf(gl_FragData[0])) || gl_FragData[0].r > 65000.0) gl_FragData[0].rgba = vec4(0.0);
		#else
			gl_FragData[0].rgb = FinalColor * 0.1;
		#endif

		#if DEBUG_VIEW == debug_DH_WATER_BLENDING
			if(gl_FragCoord.x*texelSize.x > 0.53) gl_FragData[0] = vec4(0.0);
		#endif

		gl_FragData[1] = vec4(Albedo, material);
	}
}