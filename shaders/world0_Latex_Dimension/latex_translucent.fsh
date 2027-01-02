#include "/lib/settings.glsl"
#include "/lib/util.glsl"
#include "/lib/dither.glsl"

in vec4 lmtexcoord;
float lightmap;

#include "/lib/ripples.glsl"

#undef FLASHLIGHT_BOUNCED_INDIRECT

#ifdef IS_LPV_ENABLED
#endif

#include "/lib/res_params.glsl"

in vec4 color;
uniform vec4 entityColor;
uniform float rainStrength;
uniform float isRaining;

#ifdef OVERWORLD_SHADER
	const bool shadowHardwareFiltering = true;
	uniform sampler2DShadow shadow;
	
	#ifdef TRANSLUCENT_COLORED_SHADOWS
		uniform sampler2D shadowcolor0;
		uniform sampler2DShadow shadowtex0;
		uniform sampler2DShadow shadowtex1;
	#endif

	uniform float lightSign;
	flat in vec3 WsunVec;

	flat in vec3 averageSkyCol_Clouds;
	flat in vec4 lightCol;
#endif

flat in float HELD_ITEM_BRIGHTNESS;
#if defined ENTITIES && defined IS_IRIS
	flat in int NAMETAG;
#endif

uniform sampler2D depthtex1;
uniform sampler2D depthtex0;

#ifdef DISTANT_HORIZONS
	uniform sampler2D dhDepthTex1;
#endif

uniform sampler2D colortex3;
uniform sampler2D colortex4;
uniform sampler2D colortex5;
uniform sampler2D colortex6;
uniform sampler2D colortex7;
uniform sampler2D colortex12;
uniform sampler2D colortex13;
uniform sampler2D colortex14;

uniform sampler2D texture;
uniform sampler2D specular;
uniform sampler2D normals;

#ifdef IS_LPV_ENABLED
	uniform usampler1D texBlockData;
	uniform sampler3D texLpv1;
	uniform sampler3D texLpv2;
#endif

in vec4 tangent;
in vec4 normalMat;
in vec3 binormal;
in vec3 flatnormal;

#ifdef LARGE_WAVE_DISPLACEMENT
	in vec3 shitnormal;
#endif

uniform float near;
// uniform float far;

uniform int isEyeInWater;
uniform float skyIntensityNight;
uniform float skyIntensity;
uniform ivec2 eyeBrightnessSmooth;
uniform float nightVision;

uniform float frameTimeCounter;
uniform vec2 texelSize;
uniform int framemod8;
uniform float viewWidth;
uniform float viewHeight;

uniform vec3 sunColor;
uniform float sunElevation;

uniform float waterEnteredAltitude;

#include "/lib/Shadow_Params.glsl"
#include "/lib/tonemaps.glsl"
#include "/lib/projections.glsl"
#include "/lib/sky_gradient.glsl"
#include "/lib/waterBump.glsl"

#ifdef OVERWORLD_SHADER
	uniform int worldTime;
	uniform int worldDay;

	#include "/lib/lightning_stuff.glsl"

	flat in vec4 dailyWeatherParams0;
	flat in vec4 dailyWeatherParams1;

	#define CLOUDSHADOWSONLY
	#include "/lib/volumetricClouds.glsl"
#endif

#ifdef END_SHADER
	#include "/lib/end_fog.glsl"
#endif

#ifdef IS_LPV_ENABLED
	uniform int heldItemId;
	uniform int heldItemId2;

	#include "/lib/hsv.glsl"
	#include "/lib/lpv_common.glsl"
	#include "/lib/lpv_render.glsl"
#endif

#define FORWARD_SPECULAR
#define FORWARD_ENVIORNMENT_REFLECTION
#define FORWARD_BACKGROUND_REFLECTION
#define FORWARD_ROUGH_REFLECTION

#include "/lib/specular.glsl"
#include "/lib/diffuse_lighting.glsl"

#include "/lib/TAA_jitter.glsl"

in vec3 viewVector;
vec3 getParallaxDisplacement(vec3 waterPos, vec3 playerPos) {

	float largeWaves = texture2D(noisetex, waterPos.xy / 600.0 ).b;
	float lwInv = clamp(1.0 - largeWaves, 0.0, 1.0);
 	float largeWavesCurved = pow(max(1.0 - lwInv * lwInv, 1e-6), 2.5);
 
 	float waterHeight = getWaterHeightmap(waterPos.xy, largeWaves, largeWavesCurved);
 	// waterHeight = exp(-20.0*sqrt(waterHeight));
 	waterHeight = exp(-7.0*exp(-7.0*waterHeight)) * 0.25;
	
	vec3 parallaxPos = waterPos;

	parallaxPos.xy += (viewVector.xy / max(-viewVector.z, 0.1)) * waterHeight;

	return parallaxPos;
}

vec3 applyBump(mat3 tbnMatrix, vec3 bump, float puddle_values){
	float bumpmult = puddle_values;
	bump = bump * vec3(bumpmult, bumpmult, bumpmult) + vec3(0.0f, 0.0f, 1.0f - bumpmult);

	return safeNormalize(bump*tbnMatrix);
}

vec2 CleanSample(
	int samples, float totalSamples, float noise
){

	// this will be used to make 1 full rotation of the spiral. the mulitplication is so it does nearly a single rotation, instead of going past where it started
	float variance = noise * 0.897;

	// for every sample input, it will have variance applied to it.
	float variedSamples = float(samples) + variance;
	
	// for every sample, the sample position must change its distance from the origin.
	// otherwise, you will just have a circle.
	float spiralShape = sqrt(max(variedSamples / max(totalSamples + variance, 1e-6), 0.0));

	float shape = 2.26; // this is very important. 2.26 is very specific
	float theta = variedSamples * (PI * shape);

	float x =  cos(theta) * spiralShape;
	float y =  sin(theta) * spiralShape;

	return vec2(x, y);
}

float ld(float dist) {
	return (2.0 * near) / (far + near - dist * (far - near));
}

uniform float dhFarPlane;

// #undef BASIC_SHADOW_FILTER
#ifdef OVERWORLD_SHADER
	float ComputeShadowMap(inout vec3 directLightColor, vec3 playerPos, float maxDistFade, float noise){

		// if(maxDistFade <= 0.0) return 1.0;

		// setup shadow projection
		vec3 projectedShadowPosition = toShadowSpaceProjected(playerPos);

		// un-distort
		float distortFactor = 1.0;

		#ifdef DISTORT_SHADOWMAP
			distortFactor = calcDistort(projectedShadowPosition.xy);
			projectedShadowPosition.xy *= distortFactor;
		#endif

		// hamburger
		projectedShadowPosition = projectedShadowPosition * vec3(0.5,0.5,0.5/6.0) + vec3(0.5);

		#ifdef LPV_SHADOWS
			projectedShadowPosition.xy *= 0.8;
		#endif

		float shadowmap = 0.0;
		vec3 translucentTint = vec3(0.0);

		#ifndef HAND
			projectedShadowPosition.z -= 0.0001;
		#endif

		#ifdef ENTITIES
			projectedShadowPosition.z -= 0.0002;
		#endif

		int samples = 1;
		float rdMul = 0.0;

		#ifdef BASIC_SHADOW_FILTER
			samples = int(SHADOW_FILTER_SAMPLE_COUNT * 0.5);
			rdMul = 14.0*distortFactor*d0*k/shadowMapResolution;
		#endif

		vec3 samplePos = projectedShadowPosition;
		for(int i = 0; i < samples; i++){
			#ifdef BASIC_SHADOW_FILTER
				vec2 offsetS = CleanSample(i, samples - 1, noise) * 0.3;
				samplePos.xy = projectedShadowPosition.xy + rdMul*offsetS;
			#endif

			#ifdef TRANSLUCENT_COLORED_SHADOWS

				float opaqueShadow = shadow2D(shadowtex0, samplePos).x;
				float opaqueShadowT = shadow2D(shadowtex1, samplePos).x;
				vec4 translucentShadow = texture2D(shadowcolor0, samplePos.xy);

				float clampedAlpha = clamp(translucentShadow.a, 0.0, 1.0);
				float shadowAlpha = pow(max(clampedAlpha * (2.0 - clampedAlpha), 0.0), 5.0);
				translucentShadow.rgb = safeNormalize(translucentShadow.rgb * translucentShadow.rgb + 0.0001) * (1.0 - shadowAlpha);

				shadowmap += mix(opaqueShadowT, 1.0, opaqueShadow);
				translucentTint += mix(translucentShadow.rgb, vec3(1.0), opaqueShadow);
			#else
				shadowmap += shadow2D(shadow, samplePos).x;
			#endif
		}

		#ifdef TRANSLUCENT_COLORED_SHADOWS
			// tint the lightsource color with the translucent shadow color
			directLightColor *= mix(vec3(1.0), translucentTint.rgb / samples, maxDistFade);
		#endif

		return shadowmap / samples;
		// return mix(1.0, shadowmap / samples, maxDistFade);
	}
#endif

void convertHandDepth(inout float depth) {
	float ndcDepth = depth * 2.0 - 1.0;
	ndcDepth /= MC_HAND_DEPTH;
	depth = ndcDepth * 0.5 + 0.5;
}

void Emission(
	inout vec3 Lighting,
	vec3 Albedo,
	float Emission
){
	if (Emission > 1e-5 && Emission < 254.5 / 255.0) {
		float eStrength = pow(max(Emission, 1e-5), Emissive_Curve);
		#ifdef ENTITIES
			// Translucent entities use colorFactor=1.0 and may stack a companion irisEmissive pass
			// (e.g. FbxGooHaloLayer molten/biolum shells): apply a tighter soft-knee so LabPBR _s.a
			// veins glow crisply without double-emissive bloom blowout in dark caverns or oceans.
			vec3 rawEmissive = max(Albedo, vec3(0.0)) * (1.25 * Emissive_Brightness);
			float peak = max(rawEmissive.r, max(rawEmissive.g, rawEmissive.b));
			vec3 shapedEmissive = peak > 1e-5 ? rawEmissive * (1.0 / (1.0 + peak * 0.42)) : vec3(0.0);
		#else
			vec3 rawEmissive = max(Albedo, vec3(0.0)) * (2.0 * Emissive_Brightness);
			float peak = max(rawEmissive.r, max(rawEmissive.g, rawEmissive.b));
			vec3 shapedEmissive = peak > 1e-5 ? rawEmissive * (1.0 / (1.0 + peak * 0.18)) : vec3(0.0);
		#endif
		Lighting = mix(Lighting, shapedEmissive, clamp(eStrength, 0.0, 1.0));
	}
}

uniform vec3 eyePosition;

//////////////////////////////VOID MAIN//////////////////////////////
//////////////////////////////VOID MAIN//////////////////////////////
//////////////////////////////VOID MAIN//////////////////////////////
//////////////////////////////VOID MAIN//////////////////////////////
//////////////////////////////VOID MAIN//////////////////////////////

/* RENDERTARGETS:2,7,11,14 */

void main() {
	lightmap = clamp((lmtexcoord.w - 0.9) * 10.0, 0.0, 1.0);
	if(gl_FragCoord.x * texelSize.x < 1.0  && gl_FragCoord.y * texelSize.y < 1.0){

		vec3 FragCoord = gl_FragCoord.xyz;

		vec2 tempOffset = offsets[framemod8];

		vec3 viewPos = toScreenSpace(FragCoord*vec3(texelSize/RENDER_SCALE,1.0)-vec3(vec2(tempOffset)*texelSize*0.5, 0.0));

		vec3 feetPlayerPos = toWorldSpace(viewPos);

////////////////////////////////////////////////////////////////////////////////
//////////////////////////////// MATERIAL MASKS ////////////////////////////////
////////////////////////////////////////////////////////////////////////////////
	
		float MATERIALS = normalMat.w;

		// 1.0 = water mask
		// 0.9 = entity mask
		// 0.8 = reflective entities
		// 0.7 = glass
		// 0.6 = slime & honey
		// 0.5 = ice
		// 0.4 = nether portal
		// 0.3 = hand mask

		#ifdef HAND
			MATERIALS = 0.3;
		#endif

		// bool isHand = abs(MATERIALS - 0.1) < 0.01;
		bool isWater = MATERIALS > 0.99;

		bool isReflectiveEntity = abs(MATERIALS - 0.8) < 0.01;
		bool isGlass = abs(MATERIALS - 0.7) < 0.01;
		bool isSlime = abs(MATERIALS - 0.6) < 0.01;
		bool isIce = abs(MATERIALS - 0.5) < 0.01;
		bool isNetherPortal = abs(MATERIALS - 0.4) < 0.01;
		bool isReflective = isWater || isGlass || isSlime || isIce || isNetherPortal || isReflectiveEntity;
		bool isEntity = abs(MATERIALS - 0.9) < 0.01 || isReflectiveEntity;

////////////////////////////////////////////////////////////////////////////////
/////////////////////////////////// ALBEDO /////////////////////////////////////
////////////////////////////////////////////////////////////////////////////////

		gl_FragData[0] = texture2D(texture, lmtexcoord.xy, Texture_MipMap_Bias) * color;

		float UnchangedAlpha = gl_FragData[0].a;
		#ifdef ENTITIES
			// PR #1385 parity: discard near-zero entity alpha before writing depth, colortex7, or
			// unblended colortex11 (prevents FBX goo shells, dripping ribbons, and translucent fauna
			// from clobbering underlying water/glass refraction and tint masks).
			if (UnchangedAlpha < 0.02) { discard; return; }
		#endif

		vec3 Albedo = toLinear(gl_FragData[0].rgb);

		if(isReflective && !isWater && !isSlime){
			gl_FragData[0].a *= 0.5;
		}

		if(isWater){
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

		#ifdef ENTITIES
			Albedo.rgb = mix(Albedo.rgb, entityColor.rgb, clamp(entityColor.a*1.5,0,1));
		#endif

		vec4 GLASS_TINT_COLORS = vec4(Albedo, UnchangedAlpha);

		#ifdef BIOME_TINT_WATER
			if(isWater) GLASS_TINT_COLORS.rgb = toLinear(color.rgb);
		#endif

////////////////////////////////////////////////////////////////////////////////
//////////////////////////////// NORMALS ///////////////////////////////////////
////////////////////////////////////////////////////////////////////////////////

		vec3 normal = normalMat.xyz; // in viewSpace

		#ifdef LARGE_WAVE_DISPLACEMENT
			if (isWater){
				normal = viewToWorld(normal) ;
				normal.xz = shitnormal.xy;
				normal = worldToView(normal);
			}
		#endif

		vec3 worldSpaceNormal = safeNormalize(viewToWorld(normal).xyz);
		vec2 TangentNormal = vec2(0); // for refractions

		vec3 rawT2 = cross(tangent.rgb, normal) * tangent.w;
		float rawT2Len = length(rawT2);
		bool validTbn = rawT2Len > 1e-5 && length(tangent.rgb) > 1e-5;
		vec3 tangent2 = validTbn ? rawT2 / rawT2Len : vec3(1.0, 0.0, 0.0);
		mat3 tbnMatrix = mat3(tangent.x, tangent2.x, normal.x,
							tangent.y, tangent2.y, normal.y,
							tangent.z, tangent2.z, normal.z);

		vec4 rawNormalSample = texture2D(normals, lmtexcoord.xy, Texture_MipMap_Bias);
		vec3 NormalTex = vec3(0.0, 0.0, 1.0);
		if (dot(rawNormalSample.xy, rawNormalSample.xy) > 1e-5) {
			NormalTex.xy = rawNormalSample.xy * 2.0 - 1.0;
			NormalTex.z = clamp(sqrt(max(1.0 - dot(NormalTex.xy, NormalTex.xy), 0.0)), 0.0, 1.0);
		}

		#ifndef HAND
			if(isWater){
				vec3 playerPos = toWorldSpace(viewPos);
				vec3 worldPos = playerPos + cameraPosition;
				vec3 waterPos = playerPos;

				vec3 flowDir = safeNormalize(worldSpaceNormal*10.0) * frameTimeCounter * WATER_WAVE_SPEED * (2.0 + rainStrength);
			
				vec2 newPos = worldPos.xy + abs(flowDir.xz);
				newPos = mix(newPos, worldPos.zy + abs(flowDir.zx), clamp(abs(worldSpaceNormal.x),0.0,1.0));
				newPos = mix(newPos, worldPos.xz, clamp(abs(worldSpaceNormal.y),0.0,1.0));
				waterPos.xy = newPos;
		
				waterPos.xyz = getParallaxDisplacement(waterPos, playerPos);
			
				vec3 bump = safeNormalize(getWaveNormal(waterPos, playerPos, false));

				#ifdef OVERWORLD_SHADER
					#ifdef WATER_RIPPLES
						vec3 rippleNormal = drawRipples(worldPos.xz * 5.0, frameTimeCounter) * 0.5 * isRaining * lightmap * clamp(1.0 - length(playerPos) / 128.0, 0.0, 1.0);
						bump = safeNormalize(bump + rippleNormal);
					#endif
				#endif

				float bumpmult = WATER_WAVE_STRENGTH + 0.5 * rainStrength;
				bump = bump * bumpmult + vec3(0.0, 0.0, 1.0 - bumpmult);

				NormalTex.xyz = bump;
			} else if (isSlime) {
				// Viscous liquid obsidian/pearl/rose latex micro-ripples & nighttime goo-orb rain rings
				vec3 playerPos = toWorldSpace(viewPos);
				float distSq = dot(playerPos, playerPos);
				float topMask = smoothstep(0.35, 0.85, abs(worldSpaceNormal.y));
				if (distSq < 9216.0 && topMask > 0.01) {
					vec3 worldPos = playerPos + cameraPosition;
					float distFade = clamp(1.0 - sqrt(distSq) * (1.0 / 96.0), 0.0, 1.0);
					float t = frameTimeCounter * 0.48;
					vec2 p1 = worldPos.xz * 1.35 + vec2(t * 0.42, -t * 0.31);
					vec2 p2 = worldPos.xz * 2.75 + vec2(-t * 0.28, t * 0.54);
					float n1 = texture2D(noisetex, p1 * 0.045).b - 0.5;
					float n2 = texture2D(noisetex, p2 * 0.075).g - 0.5;
					vec2 microGrad = vec2(
						cos(p1.x + n1 * 2.4) * 0.42 + sin(p2.x - p2.y + n2 * 1.8) * 0.28,
						sin(p1.y - n1 * 2.4) * 0.42 + cos(p2.y + p2.x - n2 * 1.8) * 0.28
					);
					vec3 viscousBump = vec3(microGrad * 0.14, 1.0);
					// Subtle concentric goo-orb raindrop ripples on open-sky pools during twilight/night
					#ifdef OVERWORLD_SHADER
						float nightRain = (1.0 - smoothstep(-0.08, 0.12, sunElevation)) * smoothstep(0.65, 0.92, lmtexcoord.w);
						if (nightRain > 0.02) {
							vec3 gooRipple = drawRipples(worldPos.xz * 3.6, frameTimeCounter * 0.72) * (0.28 * nightRain);
							viscousBump.xy += gooRipple.xy;
						}
					#endif
					float amp = distFade * topMask * 0.65;
					vec3 combined = vec3(NormalTex.xy + viscousBump.xy * amp, max(NormalTex.z, 0.35));
					float cLen2 = dot(combined, combined);
					NormalTex.xyz = cLen2 > 1e-8 ? combined * inversesqrt(cLen2) : vec3(0.0, 0.0, 1.0);
				}
			}
		#endif

		// tangent space normals for refraction
		TangentNormal = NormalTex.xy;

		if (validTbn && (isWater || isSlime || dot(NormalTex.xy, NormalTex.xy) > 1e-5)) {
			normal = applyBump(tbnMatrix, NormalTex.xyz, 1.0);
			worldSpaceNormal = safeNormalize(viewToWorld(normal).xyz);
		} else {
			normal = safeNormalize(normal);
			worldSpaceNormal = safeNormalize(viewToWorld(normal).xyz);
		}

		// Screen-space normal-variance specular AA in uniform control flow (matches DH_translucent.fsh)
		vec3 waterDndu = dFdx(worldSpaceNormal);
		vec3 waterDndv = dFdy(worldSpaceNormal);
		float waterSpecAa = isWater ? clamp((dot(waterDndu, waterDndu) + dot(waterDndv, waterDndv)) * 0.18, 0.0, 0.04) : 0.0;
		if (any(isnan(waterDndu)) || any(isinf(waterDndu)) || any(isnan(waterDndv)) || any(isinf(waterDndv))) waterSpecAa = 0.0;

		// TangentNormal = clamp(TangentNormal + (blueNoise()*2.0-1.0)*0.005,-1.0,1.0);
		float nameTagMask = 0.0;

		#if defined ENTITIES && defined IS_IRIS
			if(NAMETAG > 0) nameTagMask = 0.1;
		#endif

		// Keep colortex11 refraction & Glass_Tint neutral on thin non-reflective translucent entities
		// (FBX goo shells, dripping ribbons, lashes, nametags) while preserving full LabPBR surface
		// specular via NormalTex and full refraction/tint on water, glass, liquids, and slimes.
		vec2 colortex11Normal = (isEntity && !isReflectiveEntity) ? vec2(0.0) : TangentNormal;
		vec4 colortex11Tint = (isEntity && !isReflectiveEntity) ? vec4(1.0, 1.0, 1.0, 0.0) : GLASS_TINT_COLORS;
		gl_FragData[2] = vec4(encodeVec2(colortex11Normal*0.5+0.5), encodeVec2(colortex11Tint.rg), encodeVec2(colortex11Tint.ba), encodeVec2(0.0, nameTagMask));

////////////////////////////////////////////////////////////////////////////////
//////////////////////////////// SPECULARS /////////////////////////////////////
////////////////////////////////////////////////////////////////////////////////

		vec3 SpecularTex = texture2D(specular, lmtexcoord.xy, Texture_MipMap_Bias).rga;

////////////////////////////////////////////////////////////////////////////////
//////////////////////////////// DIFFUSE LIGHTING //////////////////////////////
////////////////////////////////////////////////////////////////////////////////

		vec2 lightmap = lmtexcoord.zw;

		// lightmap.y = 1.0;

		#ifndef OVERWORLD_SHADER
			lightmap.y = 1.0;
		#endif

		#if defined Hand_Held_lights && !defined LPV_ENABLED
			#ifdef IS_IRIS
				vec3 playerCamPos = eyePosition;
			#else
				vec3 playerCamPos = cameraPosition;
			#endif
		
			if(HELD_ITEM_BRIGHTNESS > 0.0){ 
				float pointLight = clamp(1.0-length((feetPlayerPos+cameraPosition)-playerCamPos)/HANDHELD_LIGHT_RANGE,0.0,1.0);
				lightmap.x  = mix(lightmap.x , HELD_ITEM_BRIGHTNESS, pointLight*pointLight);
			}
		#endif

		vec3 Indirect_lighting = vec3(0.0);
		vec3 MinimumLightColor = vec3(1.0);

		vec3 Direct_lighting = vec3(0.0);

		#ifdef OVERWORLD_SHADER
			vec3 DirectLightColor = lightCol.rgb/2400.0;
			vec3 AmbientLightColor = averageSkyCol_Clouds/900.0;

			#ifdef USE_CUSTOM_DIFFUSE_LIGHTING_COLORS
				DirectLightColor = luma(DirectLightColor) * vec3(DIRECTLIGHT_DIFFUSE_R,DIRECTLIGHT_DIFFUSE_G,DIRECTLIGHT_DIFFUSE_B);
				AmbientLightColor = luma(AmbientLightColor) * vec3(INDIRECTLIGHT_DIFFUSE_R,INDIRECTLIGHT_DIFFUSE_G,INDIRECTLIGHT_DIFFUSE_B);
			#endif

			if(!isWater && isEyeInWater == 1){
				float distanceFromWaterSurface = cameraPosition.y - waterEnteredAltitude;
				float waterdepth = max(-(feetPlayerPos.y + distanceFromWaterSurface),0.0);
				vec3 latexWaterEpsilon = vec3(Water_Absorb_R * 0.26, Water_Absorb_G * 0.48, Water_Absorb_B * 0.62);
				float refractedSunY = max(abs(WsunVec.y), 0.35);

				DirectLightColor *= exp(-latexWaterEpsilon * 0.72 * (waterdepth / refractedSunY));

				float uwSkyMask = smoothstep(0.05, 0.35, lightmap.y);
				float causticDepthMask = smoothstep(0.0, 1.25, waterdepth) * exp(-waterdepth * 0.022);
				float causticPeak = 0.0;
				if (uwSkyMask > 1e-4) {
					vec3 causticWorldPos = feetPlayerPos + cameraPosition;
					float cBase = max(waterCaustics(causticWorldPos, WsunVec) * WATER_CAUSTICS_BRIGHTNESS, 1e-5);
					float dispAmount = smoothstep(16.0, 2.0, waterdepth) * causticDepthMask;
					float cDisp = dispAmount > 0.05
						? max(waterCaustics(causticWorldPos + vec3(0.09, 0.0, -0.06), WsunVec) * WATER_CAUSTICS_BRIGHTNESS, 1e-5)
						: cBase;
					causticPeak = smoothstep(0.95, 2.55, max(cBase, cDisp)) * uwSkyMask * causticDepthMask;
					float cR = clamp(mix(cBase, cDisp, 0.12) * (1.0 + 0.32 * causticPeak), 1e-5, 3.8);
					float cG = clamp(mix(cBase, cDisp, 0.48) * (1.0 + 0.36 * causticPeak), 1e-5, 3.8);
					float cB = clamp(mix(cBase, cDisp, 0.85) * (1.0 + 0.40 * causticPeak), 1e-5, 3.8);
					vec3 causticRgb = vec3(
						pow(max(mix(1.0, cR, uwSkyMask), 1e-5), WATER_CAUSTICS_STRENGTH),
						pow(max(mix(1.0, cG, uwSkyMask), 1e-5), WATER_CAUSTICS_STRENGTH),
						pow(max(mix(1.0, cB, uwSkyMask), 1e-5), WATER_CAUSTICS_STRENGTH)
					);
					vec3 causticTint = mix(vec3(1.0), mix(vec3(0.95, 1.02, 1.08), vec3(1.14, 1.24, 1.28), causticPeak), uwSkyMask);
					DirectLightColor *= causticRgb * causticTint;
				}

				float upFacing = clamp(worldSpaceNormal.y * 0.5 + 0.5, 0.0, 1.0);
				float sunFacingBounce = 0.55 + 0.45 * clamp(dot(worldSpaceNormal, WsunVec), 0.0, 1.0);
				AmbientLightColor *= mix(vec3(1.0), vec3(0.88, 1.12, 1.22) * (1.0 + 0.26 * causticPeak * upFacing * sunFacingBounce), uwSkyMask);
			}

			float NdotL = clamp((-15 + dot(normal, safeNormalize(WsunVec*mat3(gbufferModelViewInverse)))*255.0) / 240.0  ,0.0,1.0);
			float Shadows = 1.0;

			float shadowMapFalloff = smoothstep(0.0, 1.0, min(max(1.0 - length(feetPlayerPos) / (shadowDistance+16),0.0)*5.0,1.0));
			float shadowMapFalloff2 = smoothstep(0.0, 1.0, min(max(1.0 - length(feetPlayerPos) / shadowDistance,0.0)*5.0,1.0));

			float LM_shadowMapFallback = min(max(lightmap.y-0.8, 0.0) * 25,1.0);

			vec3 shadowPlayerPos = toWorldSpace(viewPos);
			#if defined ENTITIES || defined HAND
				shadowPlayerPos += worldSpaceNormal * 0.04 + WsunVec * 0.04;
			#endif

			float eyeSkyFactor = smoothstep(0.04, 0.34, clamp(eyeBrightnessSmooth.y / 240.0, 0.0, 1.0));
			float fragCaveMask = 1.0 - smoothstep(0.02, 0.28, lightmap.y);
			float caveUnderground = (1.0 - eyeSkyFactor) * fragCaveMask;
			float caveAmbientMask = clamp(mix(fragCaveMask * 0.55, fragCaveMask, 1.0 - eyeSkyFactor), 0.0, 1.0);

			Shadows = ComputeShadowMap(DirectLightColor, shadowPlayerPos, shadowMapFalloff, blueNoise());
			Shadows *= mix(LM_shadowMapFallback, 1.0, shadowMapFalloff2);
			Shadows *= GetCloudShadow(feetPlayerPos+cameraPosition, WsunVec);
			if (isEyeInWater != 1 && caveUnderground > 1e-4) {
				float llfRawT = clamp(eyeBrightnessSmooth.y / 240.0 + lightmap.y, 0.0, 1.0);
				Shadows *= mix(1.0, llfRawT * llfRawT, caveUnderground);
			}

			Direct_lighting = DirectLightColor * NdotL * Shadows;

			vec3 indirectNormal = worldSpaceNormal / max(dot(abs(worldSpaceNormal),vec3(1.0)), 1e-6);
			float SkylightDir = clamp(indirectNormal.y*0.7+0.3,0.0,1.0);

			float skylight = mix(0.2 + 2.3*(1.0-lightmap.y), 2.5, SkylightDir);
			AmbientLightColor *= skylight;

			if (caveAmbientMask > 1e-4) {
				float nvGuard = 1.0 - clamp(nightVision, 0.0, 1.0);
				float cavernUpBounce = clamp(worldSpaceNormal.y * 0.5 + 0.5, 0.0, 1.0);
				vec3 cavernBounceTint = mix(vec3(0.58, 0.28, 1.24), vec3(0.74, 0.34, 1.14), cavernUpBounce);
				MinimumLightColor *= mix(vec3(1.0), cavernBounceTint, caveAmbientMask * nvGuard);
			}

			Indirect_lighting = doIndirectLighting(AmbientLightColor, MinimumLightColor, lightmap.y);
		#endif

		#ifdef NETHER_SHADER
			Indirect_lighting = volumetricsFromTex(worldSpaceNormal, colortex4, 0).rgb / 1200.0 / 1.5;
		#endif

		#ifdef END_SHADER
			float vortexBounds = clamp(vortexBoundRange - length(feetPlayerPos+cameraPosition), 0.0,1.0);
			vec3 lightPos = LightSourcePosition(feetPlayerPos+cameraPosition, cameraPosition,vortexBounds);

			float lightningflash = texelFetch(colortex4,ivec2(1,1),0).x/150.0;
			vec3 lightColors = LightSourceColors(vortexBounds, lightningflash);
		
			float end_NdotL = clamp(dot(worldSpaceNormal, safeNormalize(-lightPos))*0.5+0.5,0.0,1.0);
			end_NdotL *= end_NdotL;

			float fogShadow = GetEndFogShadow(feetPlayerPos+cameraPosition, lightPos);
			float endPhase = endFogPhase(lightPos);

			Direct_lighting += lightColors * endPhase * end_NdotL * fogShadow;

			vec3 AmbientLightColor = vec3(0.3,0.6,1.0) ;
			
			Indirect_lighting = AmbientLightColor + 0.7 * AmbientLightColor * dot(worldSpaceNormal, safeNormalize(feetPlayerPos));
			Indirect_lighting *= 0.1;
		#endif

	///////////////////////// BLOCKLIGHT LIGHTING OR LPV LIGHTING OR FLOODFILL COLORED LIGHTING

		#ifdef IS_LPV_ENABLED
			vec3 normalOffset = vec3(0.0);

			if(any(greaterThan(abs(viewToWorld(normalMat.xyz).xyz), vec3(1.0e-6))))
				normalOffset = 0.5*worldSpaceNormal;

			#if LPV_NORMAL_STRENGTH > 0
				if(any(greaterThan(abs(normal), vec3(1.0e-6)))) {
					vec3 texNormalOffset = -normalOffset + worldSpaceNormal;
					normalOffset = mix(normalOffset, texNormalOffset, (LPV_NORMAL_STRENGTH*0.01));
				}
			#endif

			vec3 lpvPos = GetLpvPosition(feetPlayerPos) + normalOffset;
		#else
			const vec3 lpvPos = vec3(0.0);
		#endif

		Indirect_lighting += doBlockLightLighting(vec3(TORCH_R,TORCH_G,TORCH_B), lightmap.x, feetPlayerPos, lpvPos, worldSpaceNormal);

		vec4 flashLightSpecularData = vec4(0.0);
		#ifdef FLASHLIGHT
			Indirect_lighting += calculateFlashlight(FragCoord.xy*texelSize/RENDER_SCALE, viewPos, vec3(0.0), worldSpaceNormal, flashLightSpecularData, false);
		#endif

		vec3 FinalColor = (Indirect_lighting + Direct_lighting) * Albedo;
		#if EMISSIVE_TYPE >= 1
			// Preserve per-pixel LabPBR 1.3 emissive bloom on glowing Latex Dimension translucents
			// (portal, goo glass tank, specimen tube, holo projector, stained glass windows);
			// non-emissive glass/liquids have SpecularTex.b == 0.0 or 1.0 and remain unchanged.
			Emission(FinalColor, Albedo, SpecularTex.b);
		#endif

////////////////////////////////////////////////////////////////////////////////
//////////////////////////////// SPECULAR LIGHTING /////////////////////////////
////////////////////////////////////////////////////////////////////////////////

		#ifdef DAMAGE_BLOCK_EFFECT
			#undef FORWARD_SPECULAR
		#endif

		#ifdef FORWARD_SPECULAR

			float harcodedF0 = 0.02;

			// if nothing is chosen, no smoothness and no reflectance
			vec2 specularValues = vec2(1.0, 0.0); 

			// hardcode specular values for select blocks like glass, water, and slime
			if(isReflective) specularValues = vec2(1.0, harcodedF0);
			if(isSlime) specularValues = vec2(0.93, 0.055); // glossy vulcanized rubber / liquid latex IOR ~1.6

			// detect if the specular texture is used, if it is, overwrite hardcoded values
			if(SpecularTex.r > 0.0 && SpecularTex.g <= 1.0) {
				specularValues = SpecularTex.rg;
				if(isSlime) {
					specularValues.r = max(specularValues.r, 0.90);
					specularValues.g = max(specularValues.g, 0.055);
				}
			}
		
			float f0 = isReflective ? max(specularValues.g, isSlime ? 0.055 : harcodedF0) : specularValues.g;
			bool isHand = false;

			#ifdef HAND
				isHand = true;
				f0 = max(specularValues.g, harcodedF0);
			#endif

			float roughness = specularValues.r; 

			if(UnchangedAlpha <= 0.0 && !isReflective) f0 = 0.0;

			if(f0 > 0.0){
				if(isReflective) f0 = max(f0, harcodedF0);

				float reflectance = 0.0;

				#ifndef OVERWORLD_SHADER
					vec3 WsunVec = vec3(0.0);
					vec3 DirectLightColor = WsunVec;
					float Shadows = 0.0;
				#endif

				vec3 specularReflections = specularReflections(viewPos, safeNormalize(feetPlayerPos), WsunVec, vec3(blueNoise(), vec2(interleaved_gradientNoise_temporal())), worldSpaceNormal, roughness, f0, Albedo, FinalColor * gl_FragData[0].a, DirectLightColor * Shadows, lightmap.y, isHand, isWater, reflectance, waterSpecAa, flashLightSpecularData);

				gl_FragData[0].a = gl_FragData[0].a + (1.0-gl_FragData[0].a) * reflectance;
		
				// invert the alpha blending darkening on the color so you can interpolate between diffuse and specular and keep buffer blending
				float colorFactor = 0.2;
				if(isWater) colorFactor = 1.0;
				if(isGlass) {
					colorFactor = 0.56;
					// Crisp stained-latex / containment glass grazing Fresnel sheen
					vec3 glassViewW = safeNormalize(feetPlayerPos);
					float gNdotV = clamp(dot(worldSpaceNormal, -glassViewW), 0.0, 1.0);
					float gf1 = 1.0 - gNdotV;
					float gf2 = gf1 * gf1;
					float glassFresnel = gf2 * gf2 * gf1;
					if (glassFresnel > 0.004) {
						vec3 gSky = skyFromTex(reflect(glassViewW, worldSpaceNormal), colortex4) / 1200.0;
						if (any(isnan(gSky)) || any(isinf(gSky))) gSky = vec3(0.0);
						specularReflections += max(gSky, vec3(0.0)) * (0.20 * clamp(lightmap.y, 0.10, 1.0) * glassFresnel);
					}
				}
				if(isSlime) {
					colorFactor = 0.78;
					// Glossy liquid-latex grazing Schlick Fresnel sky/cavern sheen & ripple micro-glint
					vec3 viewDirW = safeNormalize(feetPlayerPos);
					float ndotv = clamp(dot(worldSpaceNormal, -viewDirW), 0.0, 1.0);
					float f1 = 1.0 - ndotv;
					float f2 = f1 * f1;
					float grazing = f2 * f2 * f1;
					if (grazing > 0.002) {
						vec3 skyRim = skyFromTex(reflect(viewDirW, worldSpaceNormal), colortex4) / 1200.0;
						if (any(isnan(skyRim)) || any(isinf(skyRim))) skyRim = vec3(0.0);
						vec3 latexPoolRim = max(skyRim, vec3(0.0)) * (0.26 * clamp(lightmap.y, 0.12, 1.0))
							+ max(Indirect_lighting, vec3(0.0)) * 0.26;
						specularReflections += latexPoolRim * grazing;
					}
					#ifdef OVERWORLD_SHADER
						if (Shadows > 1e-4 && dot(worldSpaceNormal, WsunVec) > 0.0) {
							vec3 halfSlime = safeNormalize(WsunVec - viewDirW);
							float ndh = clamp(dot(worldSpaceNormal, halfSlime), 0.0, 1.0);
							float s2 = ndh * ndh;
							float s4 = s2 * s2;
							float s8 = s4 * s4;
							float s16 = s8 * s8;
							float s32 = s16 * s16;
							float s64 = s32 * s32;
							specularReflections += DirectLightColor * Shadows * (s64 * 0.42);
						}
					#endif
				}
				#ifdef ENTITIES
					colorFactor = 1.0;
				#endif
				gl_FragData[0].rgb = clamp(specularReflections / max(gl_FragData[0].a, 1e-4) * 0.1,0.0,65000.0) * colorFactor;
			}else{
				gl_FragData[0].rgb = clamp(FinalColor * 0.1,0.0,65000.0);
			}
		#else
			gl_FragData[0].rgb = FinalColor * 0.1;
		#endif

		#ifdef ENTITIES
			// do not allow specular to be very visible in these regions on entities
			// this helps with specular on slimes, and entities with skin overlays like piglins/players
			if(!gl_FrontFacing) {
				gl_FragData[0] = vec4(FinalColor * 0.1, UnchangedAlpha);
			}
		#endif

		#if defined DISTANT_HORIZONS && defined DH_OVERDRAW_PREVENTION && !defined HAND
			#if OVERDRAW_MAX_DISTANCE == 0
				float maxOverdrawDistance = far;
			#else
				float maxOverdrawDistance = OVERDRAW_MAX_DISTANCE;
			#endif

			float overdrawCutoff = clamp(far - 64.0, 16.0, maxOverdrawDistance);
			bool WATER = isWater
				&& texture2D(colortex7, gl_FragCoord.xy * texelSize).a > 0.0
				&& dot(feetPlayerPos, feetPlayerPos) > overdrawCutoff * overdrawCutoff
				&& texture2D(depthtex1, gl_FragCoord.xy * texelSize).x >= 1.0;

			if (WATER) {
				discard;
				return;
			}
		#endif

		if (any(isnan(gl_FragData[0])) || any(isinf(gl_FragData[0]))) {
			gl_FragData[0] = vec4(clamp(FinalColor * 0.1, 0.0, 65000.0), clamp(UnchangedAlpha, 0.0, 1.0));
		}
		gl_FragData[1] = vec4(clamp(Albedo, 0.0, 65000.0), MATERIALS);

		#if DEBUG_VIEW == debug_DH_WATER_BLENDING
			if(gl_FragCoord.x*texelSize.x < 0.47) gl_FragData[0] = vec4(0.0);
		#elif DEBUG_VIEW == debug_NORMALS
			gl_FragData[0].rgb = worldSpaceNormal * 0.1;
			gl_FragData[0].a = 1;
		#elif DEBUG_VIEW == debug_INDIRECT
			gl_FragData[0].rgb = Indirect_lighting * 0.1;
		#elif DEBUG_VIEW == debug_DIRECT
			gl_FragData[0].rgb = Direct_lighting * 0.1;
		#endif

		gl_FragData[3] = vec4(encodeVec2(lightmap.x, lightmap.y), 1, 1, 1);

		#if defined ENTITIES && defined IS_IRIS
			if(NAMETAG > 0) {
				// WHY DO THEY HAVE TO AHVE LIGHTING AAAAAAUGHAUHGUAHG
				#ifndef OVERWORLD_SHADER
					lightmap.y = 0.0;
				#endif

				vec3 nameTagLighting = Albedo.rgb * max(max(lightmap.y*lightmap.y*lightmap.y , lightmap.x*lightmap.x*lightmap.x), 0.025);

				// in vanilla they have a special blending mode/no blending, or something. i cannot change the buffer blend mode without changing the rest of the entities :/
				gl_FragData[0] = vec4(nameTagLighting.rgb * 0.1, UnchangedAlpha  * 0.75);
			}
		#endif
	}
}