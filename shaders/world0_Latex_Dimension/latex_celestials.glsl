// OalgoCraft-Bliss-Vulkan — Latex Dimension Celestial Bodies & Iridescent Rose-Violet Aurora
// Self-contained GLSL 430 helper for shaders/world0_Latex_Dimension/composite2.fsh.
// Zero extra texture samplers, zero negative-base pow() UB, angular bounding-cone early-outs
// skipping >92% of sky pixels, 100% Vulkan SPIR-V / Iris safe.

vec3 latexSafeNormalize(vec3 v) {
	float len2 = dot(v, v);
	return len2 > 1e-10 ? v * inversesqrt(max(len2, 1e-10)) : vec3(0.0, 1.0, 0.0);
}

// Renders the surreal ringed dark-pearl celestial planet (with tilted shadowed iridescent rings)
// and both companion twin crescent moons.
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
	float cosP = cos(pPitch);
	vec3 planetDir = vec3(cosP * sin(pYaw), sin(pPitch), cosP * cos(pYaw));

	vec3 outRgb = vec3(0.0);
	float outAlpha = 0.0;

	// Fast angular bounding-cone check: skips all planet + ring raymath on >92% of sky pixels
	float planetCos = dot(dir, planetDir);
	if (planetCos > 0.84) {
		vec3 pRight = latexSafeNormalize(cross(vec3(0.0, 1.0, 0.0), planetDir));
		vec3 pUp = cross(planetDir, pRight);

		const float planetDist = 10.0;
		const float planetRad = 1.05;
		vec3 planetCenter = planetDir * planetDist;

		float b = planetCos * planetDist;
		float c = planetDist * planetDist - planetRad * planetRad;
		float disc = b * b - c;
		bool hitPlanet = disc > 0.0;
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
				vec3 rel = dir * tPlane - planetCenter;
				float r2 = dot(rel, rel);
				const float ringInner = 1.38 * planetRad;
				const float ringOuter = 2.48 * planetRad;
				if (r2 >= ringInner * ringInner && r2 <= ringOuter * ringOuter) {
					float r = sqrt(max(r2, 0.0));
					float u = (r - ringInner) / (ringOuter - ringInner);
					float edgeFade = smoothstep(0.0, 0.09, u) * smoothstep(1.0, 0.86, u);
					float bands = 0.62 + 0.38 * sin(u * 26.0) * cos(u * 9.0 + 0.6);
					float cg = (u - 0.56) * 14.0;
					float cassiniGap = 1.0 - 0.72 * exp(-(cg * cg));
					float density = clamp(edgeFade * bands * cassiniGap, 0.0, 1.0);

					// Cylindrical shadow cast by the planet onto the back arc of the ring
					float proj = dot(rel, sDir);
					float shadowMask = 1.0;
					if (proj < 0.0) {
						vec3 perp = rel - sDir * proj;
						shadowMask = mix(0.16, 1.0, smoothstep(planetRad * 0.94, planetRad * 1.08, length(perp)));
					}

					vec3 innerTint = mix(vec3(1.16, 0.70, 0.92), vec3(1.28, 0.82, 0.78), dayMix);
					vec3 outerTint = mix(vec3(0.72, 0.54, 1.24), vec3(0.84, 0.62, 1.14), dayMix);
					float ringRadScale = mix(0.22, 0.36, dayMix) + 0.14 * nightMix;
					ringCol = mix(innerTint, outerTint, u) * shadowMask * ringRadScale;
					ringAlpha = density * mix(0.78, 0.58, dayMix);
					tRing = tPlane;
					hitRing = ringAlpha > 0.004;
				}
			}
		}

		vec3 planetCol = vec3(0.0);
		float planetAlpha = 0.0;
		if (hitPlanet) {
			vec3 N = latexSafeNormalize(dir * tPlanet - planetCenter);
			float nDotS = dot(N, sDir);
			float ndl = max(nDotS, 0.0);
			float td = (nDotS - 0.05) * 4.5;
			float twilightBand = exp(-(td * td));
			float ndotv = max(dot(N, -dir), 0.0);
			float omv = 1.0 - ndotv;
			float fresnel = omv * omv * omv;

			float lat = dot(N, pUp);
			float lon = atan(dot(N, pRight), dot(N, planetDir));
			float swirl = 0.5 + 0.5 * sin(lat * 9.0 + sin(lon * 3.0) * 0.7);

			vec3 darkSide = vec3(0.032, 0.014, 0.048);
			vec3 litSide = mix(vec3(0.28, 0.13, 0.24), vec3(0.46, 0.24, 0.36), swirl);
			vec3 terminatorGlow = vec3(0.95, 0.42, 0.58) * twilightBand * 0.28;
			vec3 rimGlow = mix(vec3(0.92, 0.45, 0.76), vec3(1.10, 0.72, 0.68), dayMix) * fresnel * 0.45;

			float litCurve = ndl > 1e-6 ? pow(max(ndl, 1e-6), 0.72) : 0.0;
			planetCol = (mix(darkSide, litSide, litCurve) + terminatorGlow + rimGlow) * mix(0.42, 0.55, dayMix);
			planetAlpha = smoothstep(0.0, 0.12, ndotv) * mix(0.98, 0.86, dayMix);
		}

		if (hitPlanet && hitRing) {
			if (tRing < tPlanet) {
				outRgb = mix(planetCol, ringCol, ringAlpha) + ringCol * 0.25;
			} else {
				outRgb = mix(ringCol, planetCol, planetAlpha);
			}
			outAlpha = clamp(planetAlpha + ringAlpha * (1.0 - planetAlpha), 0.0, 1.0);
		} else if (hitPlanet) {
			outRgb = planetCol;
			outAlpha = planetAlpha;
		} else if (hitRing) {
			outRgb = ringCol * ringAlpha;
			outAlpha = ringAlpha;
		}

		// Soft atmospheric scatter halo around the ringed planet (pure multiply chain = x^72, zero pow)
		float c2 = planetCos * planetCos;
		float c4 = c2 * c2;
		float c8 = c4 * c4;
		float c16 = c8 * c8;
		float c32 = c16 * c16;
		float c64 = c32 * c32;
		outRgb += vec3(0.96, 0.46, 0.78) * (c64 * c8) * (0.14 * dayMix + 0.28 * nightMix);
	}

	// Primary rose-pearl twin crescent moon (bounding-cone early-out skips >99% of sky pixels)
	float mPitch1 = pPitch + 0.16;
	float cosM1 = cos(mPitch1);
	vec3 moonDir1 = vec3(cosM1 * sin(pYaw + 0.46), sin(mPitch1), cosM1 * cos(pYaw + 0.46));
	float mCos1 = dot(dir, moonDir1);
	if (mCos1 > 0.992) {
		vec3 mCenter1 = moonDir1 * 10.0;
		const float mRad1 = 0.38;
		float mb1 = mCos1 * 10.0;
		float mDisc1 = mb1 * mb1 - (100.0 - mRad1 * mRad1);
		if (mDisc1 > 0.0) {
			vec3 mN = latexSafeNormalize(dir * (mb1 - sqrt(max(mDisc1, 0.0))) - mCenter1);
			float mLit = smoothstep(-0.08, 0.55, dot(mN, sDir));
			float mNdotV = max(dot(mN, -dir), 0.0);
			float mOm = 1.0 - mNdotV;
			float mRim = mOm * mOm * sqrt(max(mOm, 0.0));
			float mEdge = smoothstep(0.0, 0.16, mNdotV);
			vec3 mCol = vec3(0.04, 0.02, 0.06)
				+ vec3(1.02, 0.78, 0.92) * mLit * (0.44 + 0.18 * nightMix)
				+ vec3(0.92, 0.58, 1.04) * mRim * 0.24;
			outRgb = mix(outRgb, mCol, mEdge);
			outAlpha = max(outAlpha, mEdge * mix(0.96, 0.74, dayMix));
		}
	}

	// Companion smaller lavender-pearl twin crescent moon (bounding-cone early-out)
	float mPitch2 = pPitch + 0.24;
	float cosM2 = cos(mPitch2);
	vec3 moonDir2 = vec3(cosM2 * sin(pYaw - 0.52), sin(mPitch2), cosM2 * cos(pYaw - 0.52));
	float mCos2 = dot(dir, moonDir2);
	if (mCos2 > 0.995) {
		vec3 mCenter2 = moonDir2 * 10.0;
		const float mRad2 = 0.25;
		float mb2 = mCos2 * 10.0;
		float mDisc2 = mb2 * mb2 - (100.0 - mRad2 * mRad2);
		if (mDisc2 > 0.0) {
			vec3 mN = latexSafeNormalize(dir * (mb2 - sqrt(max(mDisc2, 0.0))) - mCenter2);
			float mLit = smoothstep(-0.10, 0.52, dot(mN, sDir));
			float mNdotV = max(dot(mN, -dir), 0.0);
			float mOm = 1.0 - mNdotV;
			float mRim = mOm * mOm;
			float mEdge = smoothstep(0.0, 0.18, mNdotV);
			vec3 mCol = vec3(0.035, 0.02, 0.07)
				+ vec3(0.84, 0.72, 1.08) * mLit * (0.40 + 0.16 * nightMix)
				+ vec3(0.78, 0.56, 1.15) * mRim * 0.22;
			outRgb = mix(outRgb, mCol, mEdge);
			outAlpha = max(outAlpha, mEdge * mix(0.94, 0.68, dayMix));
		}
	}

	float horizonAtten = smoothstep(0.0, 0.14, dir.y);
	return vec4(clamp(outRgb * horizonAtten, 0.0, 12.0), clamp(outAlpha * horizonAtten, 0.0, 1.0));
}

// Iridescent rose-violet-aqua upper-dome aurora shimmer harmonized with twilight/night clouds & sky
vec3 drawLatexAurora(vec3 rayDir, float dither, float dayMix, float nightMix) {
	if (rayDir.y <= 0.04 || rayDir.y >= 0.98) {
		return vec3(0.0);
	}
	float twilightMix = clamp(4.0 * dayMix * nightMix, 0.0, 1.0);
	float heightBand = smoothstep(0.04, 0.32, rayDir.y) * smoothstep(0.98, 0.50, rayDir.y);
	float strength = (0.10 * dayMix + 0.36 * twilightMix + 1.22 * nightMix) * heightBand;
	if (strength <= 1e-4) {
		return vec3(0.0);
	}
	vec4 aur = smoothstep(0.0, 1.45, aurora(rayDir, dither));
	float intensity = dot(aur.rgb, vec3(0.3333)) + aur.a * 0.55;
	if (intensity <= 1e-4) {
		return vec3(0.0);
	}
	float shimmerA = 0.5 + 0.5 * sin(rayDir.x * 7.0 - rayDir.z * 5.0 + frameTimeCounter * 0.34);
	float shimmerB = 0.5 + 0.5 * cos(rayDir.x * 4.5 + rayDir.z * 8.5 - frameTimeCounter * 0.24);
	float crestAqua = smoothstep(0.55, 0.95, shimmerB) * smoothstep(0.22, 0.58, rayDir.y) * nightMix;
	vec3 roseTint = vec3(1.32, 0.42, 0.78);
	vec3 violetTint = vec3(0.68, 0.36, 1.42);
	vec3 aquaCrestTint = vec3(0.42, 1.08, 1.32);
	vec3 twilightRoseGold = vec3(1.36, 0.72, 0.68);
	vec3 auroraHue = mix(roseTint, violetTint, shimmerA);
	auroraHue = mix(auroraHue, aquaCrestTint, crestAqua * 0.32);
	auroraHue = mix(auroraHue, twilightRoseGold, clamp(dayMix * 0.38 + twilightMix * 0.22, 0.0, 0.50));
	return auroraHue * intensity * strength;
}
