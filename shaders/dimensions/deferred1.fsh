#include "/lib/settings.glsl"
#include "/lib/projections.glsl"
#include "/lib/DistantHorizons_projections.glsl"

uniform sampler2D colortex4;
uniform sampler2D colortex1;
uniform sampler2D colortex12;

uniform vec2 texelSize;
uniform sampler2D depthtex0;
uniform sampler2D depthtex1;

#ifdef DISTANT_HORIZONS
	uniform sampler2D dhDepthTex;
	uniform sampler2D dhDepthTex1;
#endif
uniform float near;
uniform float far;

float linZ(float depth) {
	return (2.0 * near) / (far + near - depth * (far - near));
}

float linearizeDepthFast(const in float depth, const in float near, const in float far) {
	return (near * far) / (depth * (near - far) + far);
}

void convertHandDepth(inout float depth) {
	float ndcDepth = depth * 2.0 - 1.0;
	ndcDepth /= MC_HAND_DEPTH;
	depth = ndcDepth * 0.5 + 0.5;
}

vec2 decodeVec2(float a){
	const vec2 constant1 = 65535. / vec2(256., 65536.);
	const float constant2 = 256. / 255.;
	return fract(a * constant1) * constant2 ;
}

//////////////////////////////VOID MAIN//////////////////////////////
//////////////////////////////VOID MAIN//////////////////////////////
//////////////////////////////VOID MAIN//////////////////////////////
//////////////////////////////VOID MAIN//////////////////////////////
//////////////////////////////VOID MAIN//////////////////////////////

void main() {
/* RENDERTARGETS:4,12 */
	vec3 oldTex = texelFetch(colortex4, ivec2(gl_FragCoord.xy), 0).xyz;
	ivec2 qCoord = ivec2(gl_FragCoord.xy) * 4;
	ivec2 depthMax = textureSize(depthtex1, 0) - 1;

	if (any(greaterThan(qCoord, depthMax))) {
		gl_FragData[0] = vec4(oldTex, 2.0);
		gl_FragData[1] = vec4(0.0, 0.0, 0.0, 65000.0);
		return;
	}

	float newTex = texelFetch(depthtex1, qCoord, 0).x;

	float dataUnpacked = decodeVec2(texelFetch(colortex1, qCoord, 0).w).y; 
	bool hand = abs(dataUnpacked-0.75) < 0.01;

	if(hand) convertHandDepth(newTex);

	gl_FragData[1] = vec4(0.0, 0.0, 0.0, 65000.0);
	float c4Depth = 65000.0;
	if (newTex < 1.0) {
		float zLin = linZ(newTex);
		c4Depth = zLin * zLin * 65000.0;
	}
	#ifdef DISTANT_HORIZONS
		float QuarterResDepth = texelFetch(dhDepthTex, qCoord, 0).x;
		if (newTex >= 1.0 && QuarterResDepth < 1.0) {
			float dhMeters = linearizeDepthFast(QuarterResDepth, dhNearPlane, dhFarPlane);
			float dhLin = clamp((2.0 * dhMeters) / max(dhMeters + far, 1e-4), 0.0, 1.0);
			c4Depth = dhLin * dhLin * 65000.0;
		}

   		gl_FragData[1].a = (DH_ld(QuarterResDepth)*DH_ld(QuarterResDepth))*65000.0;
	#endif
	
	gl_FragData[0] = vec4(oldTex, c4Depth);
}