uniform sampler2D colortex6;
uniform vec2 texelSize;
in vec2 texcoord;
uniform float viewWidth;
uniform float viewHeight;

#define resScale (vec2(1920.0, 1080.0) / max(vec2(viewWidth, viewHeight), vec2(1920.0, 1080.0)))

vec3 gauss1D(vec2 coord,vec2 dir,float alpha,int maxIT){
	vec4 tot = vec4(0.);
	float maxTC = 0.25*resScale.y;
	float minTC = 0.;
	float invStep = 1.0 / max(2.0 * texelSize.y, 1e-6);
	int iMin = max(-maxIT, int(ceil((minTC - coord.y) * invStep - 0.25)));
	int iMax = min(maxIT, int(floor((maxTC - coord.y) * invStep - 0.25)));
	if (iMin <= iMax) {
		float k = alpha * 4.0;
		float fiMin = float(iMin);
		float weight = exp(-fiMin * fiMin * k);
		float dWeight = exp(-(2.0 * fiMin + 1.0) * k);
		float ddWeight = exp(-2.0 * k);
		for (int i = iMin; i <= iMax; i++){
			vec2 spCoord = coord + dir * texelSize * (2.0 * float(i) + 0.5);
			tot += vec4(texture2D(colortex6, spCoord).rgb, 1.0) * weight;
			weight *= dWeight;
			dWeight *= ddWeight;
		}
	}
	return  tot.rgb/max(1.0,tot.a);
}

//////////////////////////////VOID MAIN//////////////////////////////
//////////////////////////////VOID MAIN//////////////////////////////
//////////////////////////////VOID MAIN//////////////////////////////
//////////////////////////////VOID MAIN//////////////////////////////
//////////////////////////////VOID MAIN//////////////////////////////

void main() {
/* DRAWBUFFERS:6 */

	vec2 texcoord = (gl_FragCoord.xy*vec2(2.0,4.0))*texelSize;

	vec2 gaussDir = vec2(0.0,1.0);
	vec3 outColor = vec3(0.0);

	vec2 tc2 = texcoord*vec2(2.0,1.);
	vec2 tc4 = texcoord*vec2(4.0,2.)-vec2(0.5*resScale.x+4.0*texelSize.x,0.)*4.0;
	vec2 tc8 = texcoord*vec2(8.0,4.)-vec2(0.75*resScale.x+8.*texelSize.x,0.)*8.0;
	vec2 tc16 = texcoord*vec2(16.0,8.)-vec2(0.875*resScale.x+12.*texelSize.x,0.)*16.0;
	vec2 tc32 = texcoord*vec2(32.0,16.)-vec2(0.9375*resScale.x+16.*texelSize.x,0.)*32.0;
	vec2 tc64 = texcoord*vec2(64.0,32.)-vec2(0.96875*resScale.x+20.*texelSize.x,0.)*64.0;

	if (tc2.x < 1.0*resScale.x && tc2.y <= 1.0*resScale.y - 2.0*texelSize.y)
		outColor = texture2D(colortex6, texcoord / vec2(2.0, 4.0) + gaussDir * texelSize * 0.5).rgb;
	else if (tc4.x > 0.0 && tc4.y > 0.0 && tc4.x < 1.0*resScale.x && tc4.y <1.0*resScale.y)
		outColor = gauss1D(texcoord/vec2(2.0,2.0),gaussDir,0.16,3);
	else if (tc8.x > 0.0 && tc8.y > 0.0 && tc8.x < 1.0*resScale.x && tc8.y <1.0*resScale.y)
		outColor = gauss1D(texcoord*vec2(1.0,2.0)/vec2(2.0,2.0),gaussDir,0.035,6);
	else if (tc16.x > 0.0 && tc16.y > 0.0 && tc16.x < 1.0*resScale.x && tc16.y <1.0*resScale.y)
		outColor = gauss1D(texcoord*vec2(1.0,4.0)/vec2(2.0,2.0),gaussDir,0.0085,12);
	else if (tc32.x > 0.0 && tc32.y > 0.0 && tc32.x < 1.0*resScale.x && tc32.y <1.0*resScale.y)
		outColor = gauss1D(texcoord*vec2(1.0,8.0)/vec2(2.0,2.0),gaussDir,0.002,30);
	else if (tc64.x > 0.0 && tc64.y > 0.0 && tc64.x < 1.0*resScale.x && tc64.y <1.0*resScale.y)
		outColor = gauss1D(texcoord*vec2(1.0,16.0)/vec2(2.0,2.0),gaussDir,0.0005,60);

	gl_FragData[0] = vec4(clamp(outColor,0.0,65000.), 1.0);
}