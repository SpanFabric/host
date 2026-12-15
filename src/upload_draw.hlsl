Texture2D<float4> uploaded : register(t0);

float4 vertex(float2 xy : POSITION) : SV_Position {
    return float4(xy, 0.0, 1.0);
}

float4 pixel(float4 position : SV_Position) : SV_Target {
    return uploaded.Load(int3(int2(position.xy), 0));
}
