vec3 cosineHemisphereSample(vec2 Xi){
	float theta = TAU * Xi.y;

	float r = sqrt(max(Xi.x, 0.0));
	return vec3(r * cos(theta), r * sin(theta), sqrt(max(1.0 - Xi.x, 0.0)));
}

vec3 TangentToWorld(vec3 N, vec3 H){
	vec3 T = normalize(cross(abs(N.z) < 0.999 ? vec3(0.0, 0.0, 1.0) : vec3(1.0, 0.0, 0.0), N));
	vec3 B = cross(N, T);

	return vec3((T * H.x) + (B * H.y) + (N * H.z));
}

////////////////////////////////////////////////////////////////
/////////////////////////////	SSAO ///////////////////////////
////////////////////////////////////////////////////////////////

vec4 BilateralUpscale_SSAO(sampler2D tex, sampler2D depth, vec2 coord, float referenceDepth){
	ivec2 scaling = ivec2(1.0);
	ivec2 posDepth = ivec2(coord) * scaling;
	ivec2 posColor = ivec2(coord);
  	ivec2 pos = ivec2(gl_FragCoord.xy*texelSize + 1);

	ivec2 getRadius[4] = ivec2[](
   	 	ivec2(-2,-2),
	  	ivec2(-2, 0),
		ivec2( 0, 0),
		ivec2( 0,-2)
  	);

	#ifdef DISTANT_HORIZONS
		float diffThreshold = 0.0005 ;
	#else
		float diffThreshold = 0.005;
	#endif

	vec4 RESULT = vec4(0.0);
	float SUM = 0.0;

	for (int i = 0; i < 4; i++) {
		
		ivec2 radius = getRadius[i];
		#ifdef DISTANT_HORIZONS
			float offsetDepth = sqrt(texelFetch(depth, posDepth + radius * scaling + pos * scaling,0).a/65000.0);
		#else
			float offsetDepth = ld(texelFetch(depth, posDepth + radius * scaling + pos * scaling, 0).r);
		#endif

		float EDGES = abs(offsetDepth - referenceDepth) < diffThreshold ? 1.0 : 1e-5;
		
		RESULT += texelFetch(tex, posColor + radius + pos, 0) * EDGES;
		
		SUM += EDGES;
	}

	// return vec4(1,1,1,1) * SUM/4;

	return RESULT / SUM;
}

////////////////////////////////////////////////////////////////////
/////////////////////////////	RTAO/SSGI ///////////////////////////
////////////////////////////////////////////////////////////////////

vec3 rayTrace_GI(vec3 dir, vec3 position, float dither, float quality, inout float CURVE){
	vec3 clipPosition = toClipSpace3(position);
	float rayLength = ((position.z + dir.z * far * sqrt(3.0)) > -near)
					? (-near - position.z) / (abs(dir.z) > 1e-5 ? dir.z : -1e-5)
					: far * sqrt(3.0);
	vec3 direction = safeNormalize(toClipSpace3(position + dir * rayLength) - clipPosition); //convert to clip space
	direction.xy = safeNormalize(direction.xy);

	//get at which length the ray intersects with the edge of the screen
	vec3 safeDir = direction + vec3(equal(direction, vec3(0.0))) * 1e-6;
	vec3 maxLengths = (step(0.0,direction) - clipPosition)/safeDir;
	float mult = maxLengths.y;

	float biasdist = 1.0 + clamp(position.z * position.z/50.0, 0.0, 2.0); // shrink sample size as distance increases

	vec3 stepv = direction * mult/quality * vec3(RENDER_SCALE, 1.0)/biasdist;
	vec3 spos = clipPosition * vec3(RENDER_SCALE,1.0) ;

	spos.xy += TAA_Offset * texelSize * 0.5/RENDER_SCALE;

	spos += stepv * dither;

	int maxIterations = int(quality * clamp(1.0 - position.z/far, 0.1, 1.0));
	CURVE = 0.0;
	float invMaxIter = 1.0 / float(max(maxIterations, 1));
	#ifdef UseQuarterResDepth
		ivec2 c4Max = textureSize(colortex4, 0) - 1;
	#else
		ivec2 d1Max = textureSize(depthtex1, 0) - 1;
	#endif
	for(int i = 0; i < maxIterations; i++){
		if (any(lessThan(spos.xy, vec2(0.0))) || any(greaterThan(spos.xy, RENDER_SCALE))) break;
		#ifdef UseQuarterResDepth
			float c4Raw = texelFetch(colortex4, clamp(ivec2(spos.xy * viewSize * 0.25), ivec2(0), c4Max), 0).w;
			float sp = (c4Raw <= 2.5) ? 1.0 : sqrt(max(c4Raw, 0.0) / 65000.0);
		#else
			float sp = linZ(texelFetch(depthtex1, clamp(ivec2(spos.xy * viewSize), ivec2(0), d1Max), 0).r);
		#endif
		float currZ = max(linZ(spos.z), 1e-5);

		float hit = step(sp, currZ);
		float dist = abs(sp - currZ)/currZ;
		vec3 result = mix(vec3(1.1), vec3(spos.xy, invLinZ(max(sp, 1e-5)))/vec3(RENDER_SCALE, 1.0), hit * step(dist, biasdist * 0.05));
		if (result.z < 1.0){
			result.xy = clamp(result.xy, 0.0, 1.0);
			return result;
		}
		spos += stepv;
		CURVE += invMaxIter;
	}
	return vec3(1.1);
}

vec3 RT_alternate(vec3 dir, vec3 position, float noise, float stepsizes, bool isLOD, inout float CURVE){

	vec3 worldpos = mat3(gbufferModelViewInverse) * position;

	float dist = 1.0 + 2.0 * length(worldpos)/far; // step length as distance increases
	float stepSize = stepsizes/dist;

	int maxSteps = STEPS;
	vec3 clipPosition = toClipSpace3(position);
	float rayLength = ((position.z + dir.z * far * sqrt(3.0)) > -sqrt(3.0) * near)
					? (-sqrt(3.0) * near - position.z) / (abs(dir.z) > 1e-5 ? dir.z : -1e-5)
					: sqrt(3.0) * far;
	vec3 end = toClipSpace3(position + dir * rayLength) ;
	vec3 direction = end - clipPosition ; //convert to clip space

	float len = max(max(abs(direction.x) * viewSize.x, abs(direction.y) * viewSize.y)/stepSize, 1e-5);

	//get at which length the ray intersects with the edge of the screen
	vec3 safeDir = direction + vec3(equal(direction, vec3(0.0))) * 1e-6;
	vec3 maxLengths = (step(0.0,direction)-clipPosition)/safeDir;
	float mult = min(min(maxLengths.x,maxLengths.y),maxLengths.z) * 2000.0;

	vec3 stepv = direction/len;

	int iterations = min(int(min(len, mult * len)-2.0), maxSteps);

	vec3 spos = clipPosition * vec3(RENDER_SCALE, 1.0) + stepv * (noise - 0.5);
	spos.xy += TAA_Offset * texelSize * 0.5 * RENDER_SCALE;

	float biasamount = 0.00005;
	float minZ = spos.z;
	float maxZ = spos.z;
	CURVE = 0.0; 
	float invIterations = 1.0 / float(max(iterations, 1));
	#ifdef UseQuarterResDepth
		ivec2 c4Max = textureSize(colortex4, 0) - 1;
	#else
		ivec2 d1Max = textureSize(depthtex1, 0) - 1;
	#endif

  	for(int i = 0; i < iterations; i++) {
		if (any(lessThan(spos, vec3(0.0))) || any(greaterThan(spos, vec3(1.0)))) return vec3(1.1);

		#ifdef UseQuarterResDepth
			float c4Raw = texelFetch(colortex4, clamp(ivec2(spos.xy * viewSize * 0.25), ivec2(0), c4Max), 0).w;
			float spLin = (c4Raw <= 2.5) ? 1.0 : sqrt(max(c4Raw, 0.0) / 65000.0);
			float sp = invLinZ(max(spLin, 1e-5));
		#else
			float sp = texelFetch(depthtex1, clamp(ivec2(spos.xy * viewSize), ivec2(0), d1Max), 0).r;
		#endif

		float currZ = max(linZ(spos.z), 1e-5);
		float nextZ = linZ(sp);

		if(nextZ < currZ && (sp <= max(minZ, maxZ) && sp >= min(minZ, maxZ))) return vec3(spos.xy/RENDER_SCALE, sp);
		
		minZ = maxZ - biasamount/currZ;
		maxZ += stepv.z;

		spos += stepv;

		CURVE += invIterations;
	}
	return vec3(1.1);
}

vec3 ApplySSRT(
	in vec3 unchangedIndirect,
	in vec3 blockLightColor,
	in vec3 minimumLightColor,

	vec3 viewPos,
	vec3 normal,
	vec3 noise,

	float lightmap, 

	bool isGrass,
	bool isLOD
	){
	int nrays = RAY_COUNT;

	vec3 radiance = vec3(0.0);
	vec3 occlusion = vec3(0.0);
	vec3 skycontribution = vec3(0.0);

	float CURVE = 1.0;
	vec3 bouncedLight = vec3(0.0);
	mat3 mvMat = mat3(gbufferModelView);
	float invNrays = 1.0 / float(max(nrays, 1));

	for (int i = 0; i < nrays; i++) {
		int seed = (frameCounter%40000)*nrays+i;
		vec2 ij = fract(R2_samples(seed) + noise.xy);
		vec3 rayDir = TangentToWorld(normal, cosineHemisphereSample(ij));

		#if indirect_RTGI == 0 || indirect_RTGI == 1
			vec3 rayHit = RT_alternate(mvMat * rayDir, viewPos, noise.z, 10.0, isLOD, CURVE); // choc sspt 
		#elif indirect_RTGI == 2
			vec3 rayHit = rayTrace_GI(mvMat * rayDir, viewPos, noise.z, 50.0, CURVE); // ssr rt
		#endif

		float omc = 1.0 - CURVE;
		float c2 = 1.0 - omc * omc;
		float c4 = c2 * c2;
		CURVE = 1.0 - (c4 * c2);
		CURVE = mix(CURVE, 1.0, clamp(abs(viewPos.z)/far, 0.0, 1.0));

		#ifdef OVERWORLD_SHADER
			skycontribution = doIndirectLighting(skyCloudsFromTex(rayDir, colortex4).rgb/1200.0, minimumLightColor, lightmap);
			skycontribution = mix(skycontribution, vec3(luma(skycontribution)), 0.25);
			radiance += skycontribution + blockLightColor;
		#else
			skycontribution = volumetricsFromTex(rayDir, colortex4, 6.0).rgb/1200.0;
			radiance += skycontribution;
		#endif

		if (rayHit.z < 1.0){
			#if indirect_RTGI == 1 || indirect_RTGI == 2
				vec3 previousPosition = toPreviousPos(toScreenSpace(rayHit));
				previousPosition = toClipSpace3Prev(previousPosition);

				previousPosition.xy = clamp(previousPosition.xy, 0.0, 1.0);
				bouncedLight = texture2D(colortex5, previousPosition.xy).rgb;
				radiance += bouncedLight * GI_Strength;
				#ifdef OVERWORLD_SHADER
					occlusion += (skycontribution + blockLightColor) * CURVE;
				#else
					occlusion += skycontribution * CURVE;
				#endif
			#else
				occlusion += skycontribution * CURVE;
			#endif
		}
	}
	return max((radiance - occlusion) * invNrays, 0.0);
}