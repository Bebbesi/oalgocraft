#version 430 compatibility

#define OVERWORLD_SHADER
#define LATEX_DIMENSION_SHADER

#include "/lib/settings.glsl"
#include "/lib/util.glsl"
#include "/lib/dither.glsl"

#define ReflectedFog

flat in vec3 averageSkyCol_Clouds;
flat in vec3 averageSkyCol;

flat in vec3 lightSourceColor;
flat in vec3 sunColor;
flat in vec3 moonColor;
// flat in vec3 zenithColor;
// flat in vec3 rayleighAborbance; 

// flat in vec3 WsunVec;

flat in vec2 tempOffsets;

flat in float exposure;
flat in float avgBrightness;
flat in float rodExposure;
flat in float avgL2;
flat in float centerDepth;

uniform sampler2D colortex1;
uniform sampler2D colortex4;

uniform float frameTime;
uniform float frameTimeCounter;
uniform float rainStrength;
uniform float eyeAltitude;
uniform vec3 sunVec;
uniform vec2 texelSize;
uniform mat4 shadowModelViewI;
uniform float sunElevation;
uniform vec3 sunPosition;
uniform vec3 moonPosition;
uniform ivec2 eyeBrightnessSmooth;
// uniform ivec2 eyeBrightness;
uniform float caveDetection;
uniform int isEyeInWater;
uniform float nightVision;
uniform vec3 skyColor;
uniform vec3 fogColor;

vec4 lightCol;

#include "/lib/ROBOBO_sky.glsl"
#include "/lib/sky_gradient.glsl"
#include "/lib/Shadow_Params.glsl"
#include "/lib/waterBump.glsl"

#include "/lib/projections.glsl"
#include "/lib/DistantHorizons_projections.glsl"

vec3 WsunVec;
// vec3 WsunVec = normalize(LightDir);

#define DHVLFOG

// uniform float far;
uniform float near;

float linearizeDepthFast(const in float depth, const in float near, const in float far) {
	return (near * far) / (depth * (near - far) + far);
}

float invLinZ (float lindepth){
	return -((2.0*near/lindepth)-far-near)/(far-near);
}

#ifdef OVERWORLD_SHADER
	// uniform sampler2D colortex12;
	// const bool shadowHardwareFiltering = true;
	uniform sampler2DShadow shadow;

	#ifdef TRANSLUCENT_COLORED_SHADOWS
		uniform sampler2D shadowcolor0;
		uniform sampler2DShadow shadowtex0;
		uniform sampler2DShadow shadowtex1;
	#endif

	// #define TEST
	#define TIMEOFDAYFOG
	#include "/lib/lightning_stuff.glsl"

	flat in vec4 dailyWeatherParams0;
	flat in vec4 dailyWeatherParams1;

	flat in vec4 CurrentFrame_dailyWeatherParams0;
	flat in vec4 CurrentFrame_dailyWeatherParams1;

	#define VL_CLOUDS_DEFERRED

	#include "/lib/climate_settings.glsl"
	#include "/lib/volumetricClouds.glsl"
	#include "/lib/overworld_fog.glsl"
	#include "/lib/aurora.glsl"
#endif

#ifdef NETHER_SHADER
	#include "/lib/nether_fog.glsl"
#endif

#ifdef END_SHADER
	#include "/lib/end_fog.glsl"
#endif

vec3 rodSample(vec2 Xi){
	float r = sqrt(max(1.0 - Xi.x * Xi.y, 0.0));
	float phi = 2.0 * 3.14159265359 * Xi.y;

	return safeNormalize(vec3(cos(phi) * r, sin(phi) * r, Xi.x)).xzy;
}

uniform float dayChangeSmooth;
uniform bool worldTimeChangeCheck;

void main() {
/* DRAWBUFFERS:4 */
	lightCol = vec4(lightSourceColor, float(sunElevation > 1e-5) * 2.0 - 1.0);
	WsunVec = mat3(gbufferModelViewInverse) * sunVec;

	gl_FragData[0] = vec4(0.0);

	float mixhistory = 0.06;

	#ifdef OVERWORLD_SHADER

	//////////////////////////////////////////////
	/// --- STORE DAILY WEATHER PARAMETERS --- ///
	//////////////////////////////////////////////

		// the idea is to store the 8 values, coverage + density of 3 cloud layers and 2 fog density values.

		#ifdef Daily_Weather
			ivec2 pixelPos = ivec2(0,0);
			if (gl_FragCoord.x > 1 && gl_FragCoord.x < 4 && gl_FragCoord.y > 1 && gl_FragCoord.y < 2){

				mixhistory = clamp(dayChangeSmooth*dayChangeSmooth*dayChangeSmooth*0.1, frameTime*0.1, 1.0);
			
				if(gl_FragCoord.x < 2) gl_FragData[0] = vec4(CurrentFrame_dailyWeatherParams0.rgb * 10.0,1.0);
				if(gl_FragCoord.x > 2) gl_FragData[0] = vec4(CurrentFrame_dailyWeatherParams1.rgb * 10.0,1.0);
				if(gl_FragCoord.x > 3) gl_FragData[0] = vec4(CurrentFrame_dailyWeatherParams0.a * 10.0, CurrentFrame_dailyWeatherParams1.a * 10.0, 0.0, 1.0);
			}
		#endif

	///////////////////////////////
	/// --- STORE COLOR LUT --- ///
	///////////////////////////////

		vec3 AmbientLightTint = vec3(AmbientLight_R, AmbientLight_G, AmbientLight_B);

		// --- the color of the atmosphere + the average color of the atmosphere.
		vec3 skyGroundCol = vec3(0.0);
		if (gl_FragCoord.x < 18.0 || gl_FragCoord.x > 18.0 + 257.0) {
			skyGroundCol = skyFromTex(vec3(0, -1 ,0), colortex4).rgb + aurAvg;// * clamp(WsunVec.y*2.0,0.2,1.0);
		}

		/// --- Save light values
		if (gl_FragCoord.x < 1. && gl_FragCoord.y > 19.+18. && gl_FragCoord.y < 19.+18.+1)
			gl_FragData[0] = vec4(averageSkyCol_Clouds * AmbientLightTint,1.0);

		if (gl_FragCoord.x > 1. && gl_FragCoord.x < 2.  && gl_FragCoord.y > 19.+18. && gl_FragCoord.y < 19.+18.+1)
			gl_FragData[0] = vec4((skyGroundCol/150.0) * AmbientLightTint,1.0);

		#ifdef ambientLight_only
			if (gl_FragCoord.x > 6. && gl_FragCoord.x < 7.  && gl_FragCoord.y > 19.+18. && gl_FragCoord.y < 19.+18.+1)
				gl_FragData[0] = vec4(0.0,0.0,0.0,1.0);

			if (gl_FragCoord.x > 8. && gl_FragCoord.x < 9.  && gl_FragCoord.y > 19.+18. && gl_FragCoord.y < 19.+18.+1)
				gl_FragData[0] = vec4(0.0,0.0,0.0,1.0);

			if (gl_FragCoord.x > 13. && gl_FragCoord.x < 14.  && gl_FragCoord.y > 19.+18. && gl_FragCoord.y < 19.+18.+1)
				gl_FragData[0] = vec4(0.0,0.0,0.0,1.0);
		#else
			if (gl_FragCoord.x > 6. && gl_FragCoord.x < 7.  && gl_FragCoord.y > 19.+18. && gl_FragCoord.y < 19.+18.+1)
				gl_FragData[0] = vec4(lightSourceColor,1.0);

			if (gl_FragCoord.x > 8. && gl_FragCoord.x < 9.  && gl_FragCoord.y > 19.+18. && gl_FragCoord.y < 19.+18.+1)
				gl_FragData[0] = vec4(sunColor,1.0);

			if (gl_FragCoord.x > 9. && gl_FragCoord.x < 10.  && gl_FragCoord.y > 19.+18. && gl_FragCoord.y < 19.+18.+1)
				gl_FragData[0] = vec4(moonColor,1.0);
		#endif

		#if defined FLASHLIGHT && defined FLASHLIGHT_BOUNCED_INDIRECT

			// sample center pixel of albedo color, and interpolate it overtime.
			if (gl_FragCoord.x > 15 && gl_FragCoord.x < 16 && gl_FragCoord.y > 2 && gl_FragCoord.y < 3){

				mixhistory = 0.01;

				vec3 data = texelFetch(colortex1, ivec2(0.5/texelSize), 0).rgb;
				vec3 decodeAlbedo = vec3(decodeVec2(data.x).x,decodeVec2(data.y).x, decodeVec2(data.z).x);
				vec3 albedo = toLinear(decodeAlbedo);

				albedo = safeNormalize(albedo + 1e-7) * (dot(albedo,vec3(0.21, 0.72, 0.07))*0.5+0.5);

				gl_FragData[0] = vec4(albedo,1.0);
			}
		#endif

////////////////////////////////
/// --- ATMOSPHERE IMAGE --- ///
////////////////////////////////

/// --- Sky only

		if (gl_FragCoord.x > 18. && gl_FragCoord.y > 1. && gl_FragCoord.x < 18+257){
			vec2 p = clamp(floor(gl_FragCoord.xy-vec2(18.,1.))/256.+tempOffsets/256.,0.0,1.0);
			vec3 viewVector = cartToSphere(p);

			vec2 planetSphere = vec2(0.0);
			vec3 sky = vec3(0.0);
			vec3 skyAbsorb = vec3(0.0);
	
			vec3 mC = vec3(fog_coefficientMieR*1e-6, fog_coefficientMieG*1e-6, fog_coefficientMieB*1e-6);

			sky = calculateAtmosphere((averageSkyCol*4000./2.0), viewVector, vec3(0.0,1.0,0.0), WsunVec, -WsunVec, planetSphere, skyAbsorb, 10, blueNoise());

			// fade atmosphere conditions for rain away when you pass above the cloud plane.
			float heightRelativeToClouds = clamp(1.0 - max(eyeAltitude - CloudLayer0_height,0.0) / 200.0 ,0.0,1.0);
			if(rainStrength > 0.0) {
				float rv = clamp(-viewVector.y + 0.9, 0.0, 1.0);
				sky = mix(sky, 3.0 + averageSkyCol*4000.0 * (skyAbsorb*0.7+0.3), clamp(1.0 - exp((rv * rv) * -5.0),0.0,1.0) * heightRelativeToClouds * rainStrength);
			}
	
			// Latex Dimension 3-phase sky: luminous rose-gold midday <-> gilded-orchid twilight <-> velvety rose-plum night
			{
				float latexDayMix = smoothstep(-0.08, 0.22, sunElevation);
				float spDelta = (sunElevation - 0.08) * 7.5;
				float latexSunsetPeak = exp(-(spDelta * spDelta));
				float twDelta = (sunElevation - 0.03) * 6.5;
				float latexTwilight = exp(-(twDelta * twDelta));
				float h = clamp(viewVector.y, 0.0, 1.0);
				vec3 safeViewVec = dot(viewVector, viewVector) > 1e-10 ? safeNormalize(viewVector) : vec3(0.0, 1.0, 0.0);
				vec3 safeSunVec = dot(WsunVec, WsunVec) > 1e-10 ? safeNormalize(WsunVec) : vec3(0.0, 1.0, 0.0);
				float sunAlign = max(dot(safeViewVec, safeSunVec), 0.0);
				float sunA2 = sunAlign * sunAlign;
				float sunA4 = sunA2 * sunA2;
				float sunA8 = sunA4 * sunA4;
				float sunA16 = sunA8 * sunA8;
				float sunA20 = sunA16 * sunA4;
				float moonAlign = max(dot(safeViewVec, -safeSunVec), 0.0);
				float moonA2 = moonAlign * moonAlign;
				float moonA4 = moonA2 * moonA2;
				float horizonBand = exp(-6.8 * h);
				float baseLuma = max(luma(max(sky, vec3(0.0))), 1.0);

				// 1) Warm luminous rose-gold midday sunset horizon blending into coral-rose mid-sky & velvet-lavender zenith
				float horizonWarmth = clamp(sunA2 * (0.58 + 0.35 * latexSunsetPeak) + horizonBand * (0.18 + 0.28 * latexSunsetPeak), 0.0, 1.0);
				vec3 dayHorizon = mix(vec3(1.70, 0.86, 0.62), vec3(1.92, 1.06, 0.56), horizonWarmth);
				vec3 dayMid     = mix(vec3(1.34, 0.66, 0.78), vec3(1.48, 0.72, 0.72), clamp(0.25 * horizonBand + latexSunsetPeak * 0.45, 0.0, 1.0));
				vec3 dayZenith  = vec3(0.74, 0.42, 0.84);
				vec3 dayGrad    = mix(dayHorizon, dayMid, smoothstep(0.0, 0.30, h));
				dayGrad         = mix(dayGrad, dayZenith, smoothstep(0.26, 0.94, h));
				vec3 sunBloom   = vec3(1.76, 1.10, 0.64) * (sunA4 * (0.62 + 0.28 * horizonBand) + sunA20 * 1.20);
				vec3 daySky     = (dayGrad + sunBloom) * max(baseLuma, 3420.0);

				// 2) Dedicated jewel-toned twilight phase (gilded coral-rose solar horizon <-> Belt-of-Venus plum <-> imperial amethyst zenith)
				vec3 twiHorizon = mix(vec3(1.28, 0.36, 0.68), vec3(1.96, 0.78, 0.54), clamp(sunA2 * 0.75 + horizonBand * 0.22, 0.0, 1.0));
				vec3 twiMid     = vec3(0.86, 0.28, 0.76);
				vec3 twiZenith  = vec3(0.24, 0.10, 0.46);
				vec3 twiGrad    = mix(twiHorizon, twiMid, smoothstep(0.0, 0.28, h));
				twiGrad         = mix(twiGrad, twiZenith, smoothstep(0.22, 0.90, h));
				vec3 twiBloom   = vec3(1.86, 0.88, 0.56) * (sunA4 * (0.55 + 0.30 * horizonBand) + sunA20 * 1.10);
				float twiEnergy = mix(640.0, 2150.0, latexDayMix);
				vec3 twilightSky = (twiGrad + twiBloom) * max(baseLuma * 1.05, twiEnergy);

				// 3) High-contrast velvety rose-plum twilight-night sky with subtle amethyst lunar airglow
				vec3 nightHorizon = vec3(0.64, 0.15, 0.40);
				vec3 nightMid     = vec3(0.15, 0.048, 0.24);
				vec3 nightZenith  = vec3(0.042, 0.016, 0.098);
				vec3 nightGrad    = mix(nightHorizon, nightMid, smoothstep(0.0, 0.24, h));
				nightGrad         = mix(nightGrad, nightZenith, smoothstep(0.20, 0.90, h));
				vec3 lunarAirglow = vec3(0.24, 0.10, 0.36) * moonA4 * (0.45 + 0.55 * (1.0 - horizonBand));
				vec3 nightSky     = (nightGrad + lunarAirglow) * max(baseLuma * 1.25, 295.0);

				float dayExposureCurve = latexDayMix * latexDayMix * (3.0 - 2.0 * latexDayMix);
				vec3 latexSky = mix(nightSky, daySky, dayExposureCurve);
				latexSky = mix(latexSky, twilightSky, latexTwilight * 0.62);

				// Smooth 62-biome horizon atmosphere harmony via Iris-interpolated skyColor/fogColor
				vec3 safeBiomeSkySrgb = (any(isnan(skyColor)) || any(isinf(skyColor))) ? vec3(0.95, 0.59, 0.71) : clamp(skyColor, 0.0, 1.0);
				vec3 safeBiomeFogSrgb = (any(isnan(fogColor)) || any(isinf(fogColor))) ? vec3(0.88, 0.48, 0.60) : clamp(fogColor, 0.0, 1.0);
				vec3 biomeAtmosLin = toLinear(mix(safeBiomeSkySrgb, safeBiomeFogSrgb, horizonBand));
				float biomeAtmosLuma = luma(biomeAtmosLin);
				if (biomeAtmosLuma > 0.005) {
					vec3 biomeAtmosNorm = clamp(biomeAtmosLin / max(biomeAtmosLuma, 0.10), vec3(0.42), vec3(1.65));
					float biomeWeight = (0.14 + 0.14 * horizonBand) * mix(0.65, 1.0, latexDayMix);
					latexSky *= mix(vec3(1.0), biomeAtmosNorm, biomeWeight);
				}

				if (viewVector.y < 0.0) {
					float below = clamp(-viewVector.y * 4.0, 0.0, 1.0);
					vec3 groundTint = mix(vec3(0.11, 0.036, 0.14) * 245.0, vec3(0.72, 0.34, 0.44) * max(baseLuma * 0.55, 1480.0), latexDayMix);
					latexSky = mix(latexSky, groundTint, below);
				}
				sky = max(mix(sky, latexSky, 0.89), vec3(0.0));
			}

			#ifdef AEROCHROME_MODE
				sky *= vec3(0.0, 0.18, 0.35);
			#endif

			gl_FragData[0] = vec4(sky / 4000.0 , 1.0);
  
			if(worldTimeChangeCheck) mixhistory = 1.0;
		}

/// --- Sky + clouds + fog 

		if (gl_FragCoord.x > 18.+257. && gl_FragCoord.y > 1. && gl_FragCoord.x < 18+257+257.){
			vec2 p = clamp(floor(gl_FragCoord.xy-vec2(18.+257,1.))/256.+tempOffsets/256.,0.0,1.0);
			vec3 viewVector = cartToSphere(p);

			vec3 viewPos = mat3(gbufferModelView)*viewVector*1024.0;
			float noise = fract(52.9829189*fract(0.06711056*gl_FragCoord.x + 0.00583715*gl_FragCoord.y));

			vec3 rawSunW = toWorldSpace(sunPosition);
			WsunVec = dot(rawSunW, rawSunW) > 1e-10 ? safeNormalize(rawSunW) : vec3(0.0, 1.0, 0.0);
			vec3 rawMoonW = toWorldSpace(moonPosition);
			vec3 WmoonVec = dot(rawMoonW, rawMoonW) > 1e-10 ? safeNormalize(rawMoonW) : vec3(0.0, -1.0, 0.0);

			if(dot(-WmoonVec, WsunVec) < 0.9999) WmoonVec = -WmoonVec;

			WsunVec = mix(WmoonVec, WsunVec, clamp(float(sunElevation > 1e-5)*2.0-1.0 ,0.0,1.0));

			vec3 sky = texelFetch(colortex4,ivec2(gl_FragCoord.xy)-ivec2(257,0),0).rgb/150.0;
			float skyVy = clamp(viewVector.y + 1.0, 0.0, 1.0);
			float skyVy2 = skyVy * skyVy;
			sky = mix(averageSkyCol_Clouds * AmbientLightTint * 0.25, sky, skyVy2 * skyVy2 * skyVy);
	
			vec3 suncol = lightSourceColor;
			vec3 cloudGroundBounce = skyGroundCol / 30.0;
			{
				float latexDayMix = smoothstep(-0.08, 0.22, sunElevation);
				float spDelta = (sunElevation - 0.08) * 7.5;
				float latexSunsetPeak = exp(-(spDelta * spDelta));
				float twDelta = (sunElevation - 0.03) * 6.5;
				float latexTwilight = exp(-(twDelta * twDelta));
				vec3 dayScatter = mix(vec3(1.42, 0.96, 0.70), vec3(1.58, 0.82, 0.58), latexSunsetPeak * 0.55);
				vec3 twilightScatter = vec3(1.62, 0.74, 0.64);
				vec3 nightScatter = vec3(1.14, 0.56, 1.24);
				vec3 scatterHue = mix(mix(nightScatter, dayScatter, latexDayMix), twilightScatter, latexTwilight * 0.52);
				suncol *= scatterHue;

				// Harmonize cloud underside fill with aurora-violet night sky & coral-orchid twilight glow
				vec3 cloudFillTint = mix(vec3(0.92, 0.66, 1.18), vec3(1.06, 0.94, 0.96), latexDayMix);
				cloudFillTint = mix(cloudFillTint, vec3(1.18, 0.74, 1.02), latexTwilight * 0.45);
				cloudGroundBounce *= cloudFillTint;
			}

			#ifdef ambientLight_only
				suncol = vec3(0.0);
			#endif

			float rejection = 1.0;
			float cloudPlaneDistance = 0.0;
 			vec4 volumetricClouds = GetVolumetricClouds(viewPos, vec2(noise, 1.0-noise), WsunVec, suncol*2.5, cloudGroundBounce, cloudPlaneDistance);

			float atmosphereAlpha = 1.0;
			vec4 volumetricFog = GetVolumetricFog(viewPos, WsunVec, vec2(noise, 1.0-noise), suncol*2.5, cloudGroundBounce, averageSkyCol_Clouds*5.0, atmosphereAlpha, volumetricClouds.rgb, cloudPlaneDistance);

			sky = sky * volumetricClouds.a + volumetricClouds.rgb / 5.0;
			sky = sky * volumetricFog.a + volumetricFog.rgb / 5.0;

			gl_FragData[0] = vec4(sky,1.0);

			if(worldTimeChangeCheck) mixhistory = 1.0;
		}
	#endif

	#if defined NETHER_SHADER || defined END_SHADER
		vec2 fogPos = vec2(256.0 - 256.0*0.12,1.0);

		//Sky gradient with clouds
		if (gl_FragCoord.x > (fogPos.x - fogPos.x*0.22) && gl_FragCoord.y > 0.4 && gl_FragCoord.x < 535){
			vec2 p = clamp(floor(gl_FragCoord.xy-fogPos)/256.+tempOffsets/256.,-0.2,1.2);
			vec3 viewVector = cartToSphere(p);
			float noise = interleaved_gradientNoise_temporal();

	 		vec3 BackgroundColor = vec3(0.0);

			vec4 VL_Fog = GetVolumetricFog(mat3(gbufferModelView)*viewVector*256., noise, 1.0-noise);

			BackgroundColor += VL_Fog.rgb + vec3(0.5,0.75,1.0) * nightVision;

	  		gl_FragData[0] = vec4(BackgroundColor*8.0, 1.0);

		}
	#endif

	#ifdef END_SHADER
	/* ---------------------- TIMER ---------------------- */

		float flash = 0.0;
		float maxWaitTime = 5;

		float Timer = texelFetch(colortex4, ivec2(3,1), 0).x/150.0;
		Timer -= frameTime;

		if(Timer <= 0.0){
			flash = 1.0;

			float hEnd = clamp(hash11(float(frameCounter)), 0.0, 1.0);
			float hEnd2 = hEnd * hEnd;
			Timer = (hEnd2 * hEnd2 * hEnd) * maxWaitTime;
		}

		vec2 pixelPos0 = vec2(3,1);
		if (gl_FragCoord.x > pixelPos0.x && gl_FragCoord.x < pixelPos0.x + 1 && gl_FragCoord.y > pixelPos0.y && gl_FragCoord.y < pixelPos0.y + 1){
			mixhistory = 1.0;
			gl_FragData[0] = vec4(Timer, 0.0, 0.0, 1.0);
		}

	/* ---------------------- FLASHING ---------------------- */

		vec2 pixelPos1 = vec2(1,1);
		if (gl_FragCoord.x > pixelPos1.x && gl_FragCoord.x < pixelPos1.x + 1 && gl_FragCoord.y > pixelPos1.y && gl_FragCoord.y < pixelPos1.y + 1){
			mixhistory = clamp(4.0 * frameTime,0.0,1.0);
			gl_FragData[0] = vec4(flash, 0.0, 0.0, 1.0);
		}

	/* ---------------------- POSITION ---------------------- */

		vec2 pixelPos2 = vec2(2,1);
		if (gl_FragCoord.x > pixelPos2.x && gl_FragCoord.x < pixelPos2.x + 1 && gl_FragCoord.y > pixelPos2.y && gl_FragCoord.y < pixelPos2.y + 1){
			mixhistory = clamp(500.0 * frameTime,0.0,1.0);

			vec3 LastPos = (texelFetch(colortex4,ivec2(2,1),0).xyz/150.0) * 2.0 - 1.0;
		
			LastPos += (hash31(float(frameCounter / 50)) * 2.0 - 1.0);
			LastPos = LastPos * 0.5 + 0.5;

			if(Timer > maxWaitTime * 0.7 ){ 
				LastPos = vec3(0.0);
			}

			gl_FragData[0] = vec4(LastPos, 1.0);
		}
	#endif

	//Temporally accumulate sky and light values
	vec3 frameHistory = texelFetch(colortex4,ivec2(gl_FragCoord.xy),0).rgb;
	vec3 currentFrame = gl_FragData[0].rgb*150.;

	if (any(isnan(currentFrame)) || any(isinf(currentFrame))) currentFrame = vec3(0.0);
	if (any(isnan(frameHistory)) || any(isinf(frameHistory))) frameHistory = currentFrame;

	gl_FragData[0].rgb = clamp(mix(frameHistory, currentFrame, mixhistory),0.0,65000.);

	//Exposure values
	if (gl_FragCoord.x > 10. && gl_FragCoord.x < 11.  && gl_FragCoord.y > 19.+18. && gl_FragCoord.y < 19.+18.+1)
		gl_FragData[0] = vec4(exposure, avgBrightness, avgL2,1.0);
	if (gl_FragCoord.x > 14. && gl_FragCoord.x < 15.  && gl_FragCoord.y > 19.+18. && gl_FragCoord.y < 19.+18.+1)
		gl_FragData[0] = vec4(rodExposure, centerDepth,0.0, 1.0);
}
