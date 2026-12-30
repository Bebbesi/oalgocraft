// OalgoCraft-Bliss-Vulkan — Latex Dimension Celestial Bodies & Iridescent Rose-Violet Aurora
// Self-contained GLSL 430 helper for shaders/world0_Latex_Dimension/composite2.fsh.
// Zero extra texture samplers, zero division-by-zero / negative-pow traps, 100% Vulkan/Iris safe.

vec3 latexSafeNormalize(vec3 v) {
	float len2 = dot(v, v);
	return len2 > 1e-10 ? v * inversesqrt(len2) : vec3(0.0, 1.0, 0.0);
}

// Renders the surreal ringed dark-pearl celestial planet (with tilted shadowed iridescent rings)
// and a companion twin rose-pearl crescent moon.
// Returns vec4(linearRadianceRGB, occlusionAlpha).
vec4 drawLatexCelestials(vec3 rayDir, vec3 sunDir, float worldTimeTicks, float dayMix, float nightMix) {
	if (rayDir.y < -0.05) {
		return vec4(0.0);
	}

	vec3 dir = latexSafeNormalize(rayDir);
	vec3 sDir = latexSafeNormalize(sunDir);

	// Gentle celestial drift across the upper sky dome
	float drift = worldTimeTicks * (6.2831853 / 24000.0) * 0.12;
	float pYaw = -0.92 + drift;
	float pPitch = 0.62; // ~35.5 deg above horizon
	vec3 planetDir = latexSafeNormalize(vec3(
		cos(pPitch) * sin(pYaw),
		sin(pPitch),
		cos(pPitch) * cos(pYaw)
	));

	// Build stable orthonormal frame around planet center
	vec3 pRight = latexSafeNormalize(cross(vec3(0.0, 1.0, 0.0), planetDir));
	vec3 pUp = cross(planetDir, pRight);

	// Virtual ray-sphere setup: planet center at distance D = 10.0, radius R = 1.05 (~6.0 deg angular radius)
	const float planetDist = 10.0;
	const float planetRad = 1.05;
	vec3 planetCenter = planetDir * planetDist;

	// Ray-sphere intersection from origin along dir
	float b = dot(dir, planetCenter);
	float c = dot(planetCenter, planetCenter) - planetRad * planetRad;
	float disc = b * b - c;
	bool hitPlanet = (b > 0.0) && (disc > 0.0);
	float tPlanet = hitPlanet ? (b - sqrt(max(disc, 0.0))) : 1e6;

	// Tilted planetary ring plane passing through planetCenter
	vec3 ringNormal = latexSafeNormalize(pUp * 0.84 + pRight * 0.34 - planetDir * 0.42);
	float denom = dot(dir, ringNormal);
	bool hitRing = false;
	float tRing = 1e6;
	vec3 ringCol = vec3(0.0);
	float ringAlpha = 0.0;

	if (abs(denom) > 1e-4) {
		float tPlane = dot(planetCenter, ringNormal) / denom;
		if (tPlane > 0.0) {
			vec3 hitPos = dir * tPlane;
			vec3 rel = hitPos - planetCenter;
			float r = length(rel);
			const float ringInner = 1.38 * planetRad;
			const float ringOuter = 2.48 * planetRad;
			if (r >= ringInner && r <= ringOuter) {
				float u = (r - ringInner) / (ringOuter - ringInner);
				float edgeFade = smoothstep(0.0, 0.09, u) * smoothstep(1.0, 0.86, u);
				// Multi-band concentric ring structure with a subtle Cassini-like division
				float bands = 0.62 + 0.38 * sin(u * 26.0) * cos(u * 9.0 + 0.6);
				float cassiniGap = 1.0 - 0.72 * exp(-pow((u - 0.56) * 14.0, 2.0));
				float density = clamp(edgeFade * bands * cassiniGap, 0.0, 1.0);

				// Real cylindrical shadow cast by the planet onto the back arc of the ring
				float proj = dot(rel, sDir);
				float shadowMask = 1.0;
				if (proj < 0.0) {
					vec3 perp = rel - sDir * proj;
					float perpDist = length(perp);
					shadowMask = mix(0.16, 1.0, smoothstep(planetRad * 0.94, planetRad * 1.08, perpDist));
				}

				vec3 innerTint = vec3(1.18, 0.72, 0.86); // luminous rose-gold
				vec3 outerTint = vec3(0.76, 0.54, 1.15); // pearlescent lavender-violet
				vec3 bandColor = mix(innerTint, outerTint, u);
				float ringRadScale = mix(0.20, 0.36, dayMix) + 0.14 * nightMix;
				ringCol = bandColor * shadowMask * ringRadScale;
				ringAlpha = density * mix(0.78, 0.58, dayMix);
				tRing = tPlane;
				hitRing = ringAlpha > 0.004;
			}
		}
	}

	vec3 planetCol = vec3(0.0);
	float planetAlpha = 0.0;
	if (hitPlanet) {
		vec3 hitPos = dir * tPlanet;
		vec3 N = latexSafeNormalize(hitPos - planetCenter);
		float ndl = max(dot(N, sDir), 0.0);
		float twilightBand = exp(-pow((dot(N, sDir) - 0.05) * 4.5, 2.0));
		float fresnel = pow(1.0 - max(dot(N, -dir), 0.0), 3.0);

		// Glossy obsidian-pearl surface marbling
		float lat = dot(N, pUp);
		float lon = atan(dot(N, pRight), dot(N, planetDir));
		float swirl = 0.5 + 0.5 * sin(lat * 9.0 + sin(lon * 3.0) * 0.7);

		vec3 darkSide = vec3(0.032, 0.014, 0.048);
		vec3 litSide = mix(vec3(0.28, 0.13, 0.24), vec3(0.46, 0.24, 0.36), swirl);
		vec3 terminatorGlow = vec3(0.95, 0.42, 0.58) * twilightBand * 0.28;
		vec3 rimGlow = mix(vec3(0.92, 0.45, 0.76), vec3(1.10, 0.72, 0.68), dayMix) * fresnel * 0.45;

		float radScale = mix(0.42, 0.55, dayMix);
		planetCol = (mix(darkSide, litSide, pow(ndl, 0.72)) + terminatorGlow + rimGlow) * radScale;
		// Anti-aliased limb edge
		float limb = smoothstep(0.0, 0.12, max(dot(N, -dir), 0.0));
		planetAlpha = limb * mix(0.98, 0.86, dayMix);
	}

	// Composite front/back ring vs planet accurately by ray depth
	vec3 outRgb = vec3(0.0);
	float outAlpha = 0.0;
	if (hitPlanet && hitRing) {
		if (tRing < tPlanet) {
			// Ring in front of planet
			outRgb = mix(planetCol, ringCol, ringAlpha) + ringCol * 0.25;
			outAlpha = clamp(planetAlpha + ringAlpha * (1.0 - planetAlpha), 0.0, 1.0);
		} else {
			// Planet occludes back arc of ring
			outRgb = mix(ringCol, planetCol, planetAlpha);
			outAlpha = clamp(planetAlpha + ringAlpha * (1.0 - planetAlpha), 0.0, 1.0);
		}
	} else if (hitPlanet) {
		outRgb = planetCol;
		outAlpha = planetAlpha;
	} else if (hitRing) {
		outRgb = ringCol * ringAlpha;
		outAlpha = ringAlpha;
	}

	// Companion twin rose-pearl crescent moon offset nearby
	vec3 moonDir = latexSafeNormalize(vec3(
		cos(pPitch + 0.16) * sin(pYaw + 0.46),
		sin(pPitch + 0.16),
		cos(pPitch + 0.16) * cos(pYaw + 0.46)
	));
	vec3 mCenter = moonDir * 10.0;
	const float mRad = 0.36;
	float mb = dot(dir, mCenter);
	float mc = dot(mCenter, mCenter) - mRad * mRad;
	float mDisc = mb * mb - mc;
	if (mb > 0.0 && mDisc > 0.0) {
		float tm = mb - sqrt(max(mDisc, 0.0));
		vec3 mN = latexSafeNormalize(dir * tm - mCenter);
		float mLit = smoothstep(-0.08, 0.55, dot(mN, sDir));
		float mRim = pow(1.0 - max(dot(mN, -dir), 0.0), 2.5);
		float mEdge = smoothstep(0.0, 0.16, max(dot(mN, -dir), 0.0));
		vec3 mCol = (vec3(0.04, 0.02, 0.06) + vec3(0.95, 0.72, 0.88) * mLit * 0.42 + vec3(0.85, 0.55, 1.0) * mRim * 0.20);
		outRgb = mix(outRgb, mCol, mEdge);
		outAlpha = max(outAlpha, mEdge * mix(0.95, 0.72, dayMix));
	}

	// Fade gracefully near the horizon so atmospheric fog blends seamlessly
	float horizonAtten = smoothstep(0.0, 0.14, dir.y);
	return vec4(outRgb * horizonAtten, outAlpha * horizonAtten);
}

// Iridescent rose-violet upper-dome aurora shimmer leveraging Bliss's triNoise2d/aurora()
vec3 drawLatexAurora(vec3 rayDir, float dither, float dayMix, float nightMix) {
	if (rayDir.y <= 0.04 || rayDir.y >= 0.98) {
		return vec3(0.0);
	}
	float heightBand = smoothstep(0.04, 0.34, rayDir.y) * smoothstep(0.98, 0.52, rayDir.y);
	float strength = (0.14 * dayMix + 1.15 * nightMix) * heightBand;
	if (strength <= 1e-4) {
		return vec3(0.0);
	}
	vec4 aur = smoothstep(0.0, 1.45, aurora(rayDir, dither));
	float intensity = dot(aur.rgb, vec3(0.3333)) + aur.a * 0.55;
	if (intensity <= 1e-4) {
		return vec3(0.0);
	}
	float shimmer = 0.5 + 0.5 * sin(rayDir.x * 7.0 - rayDir.z * 5.0 + frameTimeCounter * 0.35);
	vec3 roseTint = vec3(1.28, 0.42, 0.76);
	vec3 violetTint = vec3(0.72, 0.38, 1.35);
	vec3 peachTint = vec3(1.30, 0.74, 0.68);
	vec3 auroraHue = mix(mix(roseTint, violetTint, shimmer), peachTint, dayMix * 0.35);
	return auroraHue * intensity * strength;
}

