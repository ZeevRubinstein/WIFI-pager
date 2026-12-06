// Deterministic orthographic triangle rasterizer. Input: uint32 W,H,N followed
// by N float32 records (three XYZ screen vertices, then linear RGB 0..255).
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <fstream>
#include <iostream>
#include <limits>
#include <vector>
int main(int argc,char**argv){
 if(argc!=3)return 2;
 std::ifstream in(argv[1],std::ios::binary);
 uint32_t w,h,n;in.read((char*)&w,4);in.read((char*)&h,4);in.read((char*)&n,4);
 std::vector<float> depth(size_t(w)*h,-std::numeric_limits<float>::infinity());
 std::vector<uint8_t> rgba(size_t(w)*h*4,0);
 for(uint32_t t=0;t<n;t++){
  float q[12];in.read((char*)q,sizeof q);if(!in)return 3;
  float ax=q[0],ay=q[1],az=q[2],bx=q[3],by=q[4],bz=q[5],cx=q[6],cy=q[7],cz=q[8];
  float den=(by-cy)*(ax-cx)+(cx-bx)*(ay-cy);if(std::abs(den)<1e-7)continue;
  int x0=std::max(0,int(std::floor(std::min({ax,bx,cx}))));
  int x1=std::min(int(w)-1,int(std::ceil(std::max({ax,bx,cx}))));
  int y0=std::max(0,int(std::floor(std::min({ay,by,cy}))));
  int y1=std::min(int(h)-1,int(std::ceil(std::max({ay,by,cy}))));
  for(int y=y0;y<=y1;y++)for(int x=x0;x<=x1;x++){
   float a=((by-cy)*(x+.5f-cx)+(cx-bx)*(y+.5f-cy))/den;
   float b=((cy-ay)*(x+.5f-cx)+(ax-cx)*(y+.5f-cy))/den;
   float c=1-a-b;if(a<-.00001||b<-.00001||c<-.00001)continue;
   float z=a*az+b*bz+c*cz;size_t p=size_t(y)*w+x;
   if(z<=depth[p])continue;depth[p]=z;
   for(int k=0;k<3;k++)rgba[4*p+k]=uint8_t(std::clamp(q[9+k],0.f,255.f));
   rgba[4*p+3]=255;
  }
 }
 std::ofstream out(argv[2],std::ios::binary);out.write((char*)rgba.data(),rgba.size());
 std::cout<<n<<" triangles, "<<w<<" x "<<h<<" pixels\n";
}
