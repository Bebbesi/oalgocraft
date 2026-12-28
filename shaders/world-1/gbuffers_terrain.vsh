#version 430 compatibility

#define WORLD
#define NETHER_SHADER
#ifdef IRIS_FEATURE_TESSELLATION_SHADERS
	#define NEURAL_TESSELLATION_STAGE
#endif

#include "/dimensions/all_solid.vsh"
