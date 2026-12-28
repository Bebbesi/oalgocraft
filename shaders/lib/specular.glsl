float invLinZ (float lindepth){
	return -((2.0*near/lindepth)-far-near)/(far-near);
}

float linZ(float depth) {
	return (2.0 * near) / (far + near - depth * (far - near));
	// l = (2*n)/(f+n-d(f-n))
	// f+n-d(f-n) = 2n/l
	// -d(f-n) = ((2n/l)-f-n)
	// d = -((2n/l)-f-n)/(f-n)
}

void frisvad(in vec3 n, out vec3 f, out vec3 r) {
	if(n.z < -0.9) {
		f = vec3(0.,-1,0);
		r = vec3(-1, 0, 0);
	} else {
		float a = 1./(1.+n.z);
		float b = -n.x*n.y*a;
		f = vec3(1. - n.x*n.x*a, b, -n.x) ;
		r = vec3(b, 1. - n.y*n.y*a , -n.y);
	}
}

mat3 CoordBase(vec3 n){
	vec3 x,y;
	frisvad(n,x,y);
	return mat3(x,y,n);
}

#if __VERSION__ < 400
float fma(float a,float b,float c){
	return a * b + c;
}
#endif

vec3 SampleVNDFGGX(
	vec3 viewerDirection, // Direction pointing towards the viewer, oriented such that +Z corresponds to the surface normal
	float alpha, // Roughness parameter along X and Y of the distribution
	vec2 xy // Pair of uniformly distributed numbers in [0, 1]
){
	// Transform viewer direction to the hemisphere configuration
	viewerDirection = normalize(vec3( alpha * 0.5 * viewerDirection.xy, viewerDirection.z));

	// Sample a reflection direction off the hemisphere
	const float tau = 6.2831853; // 2 * pi
	float phi = tau * xy.x;

	float cosTheta = fma(1.0 - xy.y, 1.0 + viewerDirection.z, -viewerDirection.z);
	float sinTheta = sqrt(clamp(1.0 - cosTheta * cosTheta, 0.0, 1.0));

	sinTheta = clamp(sinTheta,0.0,1.0);
	cosTheta = clamp(cosTheta,sinTheta*0.5,1.0);

	
	vec3 reflected = vec3(vec2(cos(phi), sin(phi)) * sinTheta, cosTheta);

	// Evaluate halfway direction
	// This gives the normal on the hemisphere
	vec3 halfway = reflected + viewerDirection;

	// Transform the halfway direction back to hemiellispoid configuation
	// This gives the final sampled normal
	return normalize(vec3(alpha * halfway.xy, halfway.z));
}

vec3 GGX(vec3 n, vec3 v, vec3 l, float r, vec3 f0, vec3 metalAlbedoTint) {
	r = max(r * r, 0.0001);

	vec3 h = safeNormalize(l + v);
	float dotLH = clamp(dot(h, l), 0.0, 1.0);
	float dotNH = clamp(dot(n, h), 0.0, 1.0);
	float dotNL = clamp(dot(n, l), 0.0, 1.0);
    
	float denom = dotNH * (r - 1.0) + 1.0;
	denom = max(3.141592653589793 * denom * denom, 1e-6);
	float D = r / denom;

	vec3 F = (f0 + (1. - f0) * exp2((-5.55473*dotLH-6.98316)*dotLH)) * metalAlbedoTint;
	float k2 = .25 * r;

	return dotNL * D * F / max(dotLH*dotLH*(1.0-k2)+k2, 1e-6);
}

float shlickFresnelRoughness(float XdotN, float roughness){

	float shlickFresnel = clamp(1.0 + XdotN,0.0,1.0);

	float curves = exp(-4.0*pow(max(1.0-(roughness), 0.0),2.5));
	float brightness = exp(-3.0*pow(max(1.0-sqrt(max(roughness, 0.0)), 0.0),3.50));

	shlickFresnel = pow(max(1.0-pow(max(1.0-shlickFresnel, 0.0), mix(1.0, 1.9, curves)), 0.0),mix(5.0, 2.6, curves));
	shlickFresnel = mix(0.0, mix(1.0,0.065,  brightness) , clamp(shlickFresnel,0.0,1.0));
	
	return shlickFresnel;
}

vec3 rayTraceSpeculars(vec3 dir, vec3 position, float dither, float quality, bool hand, inout float reflectionLength, float fresnel){

	float biasAmount = mix(0.0001, 0.00002, fresnel);

	vec3 clipPosition = toClipSpace3(position);
	float rayLength = ((position.z + dir.z * far * sqrt(3.0)) > -near)
					? (-near - position.z) / (abs(dir.z) > 1e-5 ? dir.z : -1e-5)
					: far * sqrt(3.0);
	vec3 direction = safeNormalize(toClipSpace3(position+dir*rayLength)-clipPosition);  //convert to clip space
	direction.xy = safeNormalize(direction.xy);

	//get at which length the ray intersects with the edge of the screen
	vec3 safeDir = direction + vec3(equal(direction, vec3(0.0))) * 1e-6;
	vec3 maxLengths = (step(0.0,direction)-clipPosition) / safeDir;
	float mult = min(min(maxLengths.x,maxLengths.y),maxLengths.z);

	vec3 stepv = direction * mult / max(quality, 1.0) * vec3(RENDER_SCALE,1.0);
	float invQuality = 1.0 / max(quality, 1.0);

	vec3 spos = clipPosition*vec3(RENDER_SCALE,1.0) + stepv*(dither-0.5);
	
	#ifdef DEFERRED_SPECULAR
		spos.xy += TAA_Offset*texelSize*0.5/RENDER_SCALE;
	#endif

	float minZ = spos.z;
	float maxZ = spos.z;
	ivec2 c4Max = textureSize(colortex4, 0) - 1;
	
  	for (int i = 0; i <= int(quality); i++) {
		if (any(lessThan(spos.xy, vec2(0.0))) || any(greaterThan(spos.xy, RENDER_SCALE))) break;

		ivec2 c4Coord = clamp(ivec2(spos.xy / texelSize * 0.25), ivec2(0), c4Max);
		float spLinear = sqrt(max(texelFetch(colortex4, c4Coord, 0).a, 0.0) / 65000.0);
		float sp = invLinZ(max(spLinear, 1e-5));
				
		float currZ = linZ(spos.z);

		if(sp < max(minZ,maxZ) && sp > min(minZ,maxZ)) return vec3(spos.xy/RENDER_SCALE,sp);

		minZ = maxZ - biasAmount / max(currZ, 1e-5);
		maxZ += stepv.z;

		spos += stepv;

		reflectionLength += invQuality;
  	}
	return vec3(1.1);
}

vec4 screenSpaceReflections(
	vec3 reflectedVector,
	vec3 viewPos,
	float noise,

	bool isHand,
	float roughness,
	float fresnel

){
	vec4 reflection = vec4(0.0);
	float reflectionLength = 0.0;
	float quality = mix(0.5 * reflection_quality, reflection_quality, fresnel);

	vec3 raytracePos = rayTraceSpeculars(reflectedVector, viewPos, noise, quality, isHand, reflectionLength, fresnel);

	if (raytracePos.z >= 1.0) return reflection;
	
	// use higher LOD as the reflection goes on, to blur it. this helps denoise a little.

	float value = 0.1;
	reflectionLength = min(max(reflectionLength - value, 0.0)/(1.0-value), 1.0);

	float LOD = mix(0.0, 6.0*(1.0-exp(-15.0*sqrt(roughness))), 1.0-pow(1.0-reflectionLength,5.0));
	// float LOD = mix(0.0, 6.0*pow(roughness,0.1), 1.0-pow(1.0-reflectionLength,5.0));
	// float LOD = clamp(pow(reflectionLength, pow(1.0-sqrt(roughness),5.0) * 3.0) * 6.0, 0.0, 6.0*pow(roughness,0.1));

	vec3 previousPosition = toPreviousPos(toScreenSpace(raytracePos));
	previousPosition.xy = projMAD(gbufferPreviousProjection, previousPosition).xy / -previousPosition.z * 0.5 + 0.5;

	// fix UV pos dragging behind due to hand not having a good previous frame position.
	previousPosition.xy = isHand ? raytracePos.xy : previousPosition.xy;

	previousPosition.xy = clamp(previousPosition.xy, 0.0, 1.0);
	reflection.a = 1.0;
		
	#ifdef FORWARD_SPECULAR
		// vec2 clampedRes = max(vec2(viewWidth,viewHeight),vec2(1920.0,1080.));
		// vec2 resScale = vec2(1920.,1080.)/clampedRes;
		// vec2 bloomTileUV = (((previousPosition.xy/texelSize)*2.0 + 0.5)*texelSize/2.0) / clampedRes*vec2(1920.,1080.);
		// reflection.rgb = texture2D(colortex6, bloomTileUV / 4.0).rgb;
		reflection.rgb = texture2D(colortex5, previousPosition.xy).rgb;
	#else
		reflection.rgb = textureLod(colortex5, previousPosition.xy, LOD).rgb;
	#endif

	// reflection.rgb = vec3(LOD/6);

	// vec2 clampedRes = max(vec2(viewWidth,viewHeight),vec2(1920.0,1080.));
	// vec2 resScale = vec2(1920.,1080.)/clampedRes;
	// vec2 bloomTileUV = (((previousPosition.xy/texelSize)*2.0 + 0.5)*texelSize/2.0) / clampedRes*vec2(1920.,1080.);

	// vec2 bloomTileoffsetUV[6] = vec2[](
	// bloomTileUV / 4.,
	// bloomTileUV / 8.   + vec2(0.25*resScale.x+2.5*texelSize.x, 		.0),
	// bloomTileUV / 16.  + vec2(0.375*resScale.x+4.5*texelSize.x, 	.0),
	// bloomTileUV / 32.  + vec2(0.4375*resScale.x+6.5*texelSize.x, 	.0),
	// bloomTileUV / 64.  + vec2(0.46875*resScale.x+8.5*texelSize.x,  	.0),
	// bloomTileUV / 128. + vec2(0.484375*resScale.x+10.5*texelSize.x,	.0)
	// );
	// reflectLength = pow(1-pow(1-reflectLength,2),5) * 6;
	// reflectLength = (exp(-4*(1-reflectLength))) * 6;
	// Reflections.rgb = texture2D(colortex6, bloomTileoffsetUV[0]).rgb;

	return reflection;
}

float getReflectionVisibility(float f0, float roughness){

	// the goal is to determine if the reflection is even visible. 
	// if it reaches a point in smoothness or reflectance where it is not visible, allow it to interpolate to diffuse lighting.
	float thresholdValue = Roughness_Threshold;

	if(thresholdValue < 0.01) return 0.0;

	// the visibility gradient should only happen for dialectric materials. because metal is always shiny i guess or something
	float dialectrics = max(f0*255.0 - 26.0,0.0)/229.0;
	float value = 0.35; // so to a value you think is good enough.
	float thresholdA = min(max( (1.0-dialectrics) - value, 0.0)/value, 1.0);

	// use perceptual smoothness instead of linear roughness. it just works better i guess
	float smoothness = 1.0-sqrt(roughness);
	value = thresholdValue; // this one is typically want you want to scale.
	float thresholdB = min(max(smoothness - value, 0.0)/value, 1.0);
	
	// preserve super smooth reflections. if thresholdB's value is really high, then fully smooth, low f0 materials would be removed (like water).
	value = 0.1; // super low so only the smoothest of materials are includes.
	float thresholdC = 1.0-min(max(value - (1.0-smoothness), 0.0)/value, 1.0);
	
	float visibilityGradient = max(thresholdA*thresholdC - thresholdB,0.0);

	// a curve to make the gradient look smooth/nonlinear. just preference
	visibilityGradient = 1.0-visibilityGradient;
	visibilityGradient *=visibilityGradient;
	visibilityGradient = 1.0-visibilityGradient;
	visibilityGradient *=visibilityGradient;

	return visibilityGradient;
}

// derived from N and K from labPBR wiki https://shaderlabs.org/wiki/LabPBR_Material_Standard
// using ((1.0 - N)^2 + K^2) / ((1.0 + N)^2 + K^2)
const vec3 HCM_F0 [8] = vec3[](
	vec3(0.531228825312, 0.51235724246, 0.495828545714),// iron	
	vec3(0.944229966045, 0.77610211732, 0.373402004593),// gold		
	vec3(0.912298031535, 0.91385063144, 0.919680580954),// Aluminum
	vec3(0.55559681715,  0.55453707574, 0.554779427513),// Chrome
	vec3(0.925952196272, 0.72090163805, 0.504154241735),// Copper
	vec3(0.632483812932, 0.62593707362, 0.641478899539),// Lead
	vec3(0.678849234658, 0.64240055565, 0.588409633571),// Platinum
	vec3(0.961999998804, 0.94946811207, 0.922115710997)	// Silver
);

vec3 specularReflections(
	in vec3 viewPos, // toScreenspace(vec3(screenUV, depth))
	in vec3 playerPos, // normalized
	in vec3 lightPos, // should be in world space
	in vec3 noise, // x = bluenoise y = interleaved gradient noise

	in vec3 normal, // normals in world space
	in float roughness, // red channel of specular texture _S
	in float f0, // green channel of specular texture _S
	in vec3 albedo, 
	in vec3 diffuseLighting, 
	in vec3 lightColor, // should contain the light's color and shadows.

	in float lightmap, // in anything other than world0, this should be 1.0;
	in bool isHand // mask for the hand

	#ifdef FORWARD_SPECULAR
	, bool isWater
	, inout float reflectanceForAlpha
	#endif

	,in vec4 flashLight_stuff
){
	#ifdef FORWARD_SPECULAR
		lightmap = pow(min(max(lightmap-0.6,0.0)*2.5,1.0),2.0);
	#else
		lightmap = clamp((lightmap-0.8)*7.0, 0.0,1.0);
	#endif

	roughness = 1.0 - roughness; 
	roughness *= roughness;

	f0 = f0 == 0.0 ? 0.02 : f0;

	// if(isHand){
		// f0 = 0.9;
		// roughness = 0.0;
	// }
	bool isMetal = f0 > 229.5/255.0;

	float shlickFresnel = shlickFresnelRoughness(dot(playerPos, normal), roughness);
	#if defined FORWARD_SPECULAR && defined SNELLS_WINDOW
		if(isEyeInWater == 1 && isWater) shlickFresnel = mix(shlickFresnel, 1.0, min(max(0.98 - (1.0-shlickFresnel),0.0)/(1.0-0.98),1.0));
	#endif

	// F0 <  230 dialectrics
	// F0 >= 230 hardcoded metal f0
	// F0 == 255 use albedo for f0
	albedo = f0 == 1.0 ? sqrt(max(albedo, vec3(0.0))) : albedo;
	// For LabPBR hardcoded metals (F0=230..237), HCM_F0 already encodes physical metal reflectance;
	// avoid squaring brightness against linear albedo while preserving subtle brushed albedo texture!
	vec3 metalAlbedoTint = isMetal ? (f0 == 1.0 ? albedo : mix(vec3(1.0), sqrt(max(albedo, vec3(0.05))), 0.35)) : vec3(1.0);
	// get F0 values for hardcoded metals.
	vec3 hardCodedMetalsF0 = f0 == 1.0 ? albedo : HCM_F0[int(clamp(f0*255.0 - 229.5,0.0,7.0))];
	vec3 reflectance = isMetal ? hardCodedMetalsF0 : vec3(f0);
	vec3 F0 = (reflectance + (1.0-reflectance) * shlickFresnel) * metalAlbedoTint;

	#ifdef FORWARD_SPECULAR
		reflectanceForAlpha = clamp(dot(F0, vec3(0.3333333)), 0.0,1.0);
	#endif

	vec3 specularReflections = diffuseLighting;

	float reflectionVisibilty = getReflectionVisibility(f0, roughness);

	#if defined DEFERRED_BACKGROUND_REFLECTION || defined FORWARD_BACKGROUND_REFLECTION || defined DEFERRED_ENVIORNMENT_REFLECTION || defined FORWARD_ENVIORNMENT_REFLECTION
		if(reflectionVisibilty < 1.0){
			// get reflected vector (only needed when reflections are visible)
			#if defined FORWARD_ROUGH_REFLECTION || defined DEFERRED_ROUGH_REFLECTION
				mat3 basis = CoordBase(normal);
				vec3 viewDir = -playerPos * basis;
				vec3 samplePoints = SampleVNDFGGX(viewDir, roughness, noise.xy);
				vec3 reflectedVector_L = isHand ? reflect(playerPos, normal) : (basis * reflect(-normalize(viewDir), samplePoints));
			#else
				vec3 reflectedVector_L = reflect(playerPos, normal);
			#endif
			
			#if defined DEFERRED_BACKGROUND_REFLECTION || defined FORWARD_BACKGROUND_REFLECTION
				#if !defined OVERWORLD_SHADER && !defined FORWARD_SPECULAR
					vec3 backgroundReflection = volumetricsFromTex(reflectedVector_L, colortex4, roughness).rgb / 1200.0;
				#else
					vec3 backgroundReflection = skyCloudsFromTex(reflectedVector_L, colortex4).rgb / 1200.0;
					
					if(isEyeInWater == 1) backgroundReflection *= exp(-vec3(Water_Absorb_R, Water_Absorb_G, Water_Absorb_B) * 15.0)*2.0;
				#endif
			#endif

			#if defined DEFERRED_ENVIORNMENT_REFLECTION || defined FORWARD_ENVIORNMENT_REFLECTION
				vec4 enviornmentReflection = screenSpaceReflections(mat3(gbufferModelView) * reflectedVector_L, viewPos, noise.y, isHand, roughness, shlickFresnel);
				// Preserve multi-bounce ambient floor on satin/brushed metals so iron/gold/copper gleam instead of turning black in shade.
				float metalDiffuseFloor = mix(0.18, 0.34, clamp(roughness, 0.0, 1.0));
				vec3 DarkenedDiffuseLighting = isMetal ? diffuseLighting * max(metalDiffuseFloor, (1.0-enviornmentReflection.a) * (1.0-lightmap)) : diffuseLighting;
			#else
				float metalDiffuseFloor = mix(0.18, 0.34, clamp(roughness, 0.0, 1.0));
				vec3 DarkenedDiffuseLighting = isMetal ? diffuseLighting * max(metalDiffuseFloor, (1.0-lightmap)) : diffuseLighting;
			#endif

			// composite all the different reflections together
			#if defined DEFERRED_BACKGROUND_REFLECTION || defined FORWARD_BACKGROUND_REFLECTION
				specularReflections = mix(DarkenedDiffuseLighting, backgroundReflection, lightmap);
			#endif

			#if defined DEFERRED_ENVIORNMENT_REFLECTION || defined FORWARD_ENVIORNMENT_REFLECTION
				specularReflections = mix(specularReflections, enviornmentReflection.rgb, enviornmentReflection.a);
			#endif

			specularReflections = mix(DarkenedDiffuseLighting, specularReflections, F0);

			// lerp back to diffuse lighting if the reflection has not been deemed visible enough
			specularReflections = mix(specularReflections, diffuseLighting, reflectionVisibilty);
		}
	#endif

	#ifdef OVERWORLD_SHADER
		if (max(max(lightColor.r, lightColor.g), lightColor.b) > 1e-6 && dot(normal, lightPos) > 0.0) {
			vec3 lightSourceReflection = Sun_specular_Strength * lightColor * GGX(normal, -playerPos, lightPos, roughness, reflectance, metalAlbedoTint);
			specularReflections += lightSourceReflection;
		}
	#endif

	#if defined FLASHLIGHT_SPECULAR && (defined DEFERRED_SPECULAR || defined FORWARD_SPECULAR)
		if (flashLight_stuff.a > 1e-6) {
			vec3 flashLightReflection = vec3(FLASHLIGHT_R,FLASHLIGHT_G,FLASHLIGHT_B) * flashLight_stuff.a * GGX(normal, -flashLight_stuff.xyz, -flashLight_stuff.xyz, roughness, reflectance, metalAlbedoTint);
			specularReflections += flashLightReflection;
		}
	#endif

	return specularReflections;
}