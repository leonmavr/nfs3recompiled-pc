/* The drawing of tools/track_map.py, which compiles and runs it: triangles seen from straight above, the highest one kept.
 * Reads tri.bin and tex.bin in the current folder; writes z.bin (heights) and c.bin (colour, and the triangle's class). */
#include <cstdio>
#include <cstdlib>
#include <cmath>
#include <vector>
#include <algorithm>
#include <fstream>
#include <cstring>
struct Tri{float p[3][5];float r,g,b;int tex,cls;};
struct Mip{int w,h;std::vector<float> px;};
int main(int c,char**v){int W=atoi(v[1]),H=atoi(v[2]);float x0=atof(v[3]),z1=atof(v[4]),s=atof(v[5]);
 std::vector<std::vector<Mip>> T;FILE*f=fopen("tex.bin","rb");int n;fread(&n,4,1,f);
 for(int i=0;i<n;i++){int w,h;fread(&w,4,1,f);fread(&h,4,1,f);std::vector<unsigned char>b(w*h*4);fread(b.data(),1,b.size(),f);
  Mip m{w,h,std::vector<float>(b.size())};for(int k=0;k<w*h;k++){float a=b[k*4+3]/255.f;for(int j=0;j<3;j++)m.px[k*4+j]=b[k*4+j]*a;m.px[k*4+3]=a;}
  std::vector<Mip>L{m};while(L.back().w>1||L.back().h>1){const Mip&o=L.back();Mip q{std::max(1,o.w/2),std::max(1,o.h/2),{}};q.px.resize(q.w*q.h*4);
   for(int y=0;y<q.h;y++)for(int x=0;x<q.w;x++)for(int j=0;j<4;j++){float t=0;for(int a=0;a<2;a++)for(int d=0;d<2;d++)t+=o.px[(std::min(o.h-1,y*2+a)*o.w+std::min(o.w-1,x*2+d))*4+j];q.px[(y*q.w+x)*4+j]=t/4;}L.push_back(q);}
  T.push_back(L);}
 fclose(f);std::vector<float>Z(size_t(W)*H,-1e9f);std::vector<unsigned char>C(size_t(W)*H*4,0);
 f=fopen("tri.bin","rb");Tri t;while(fread(&t,sizeof t,1,f)==1){float X[3],Y[3];for(int k=0;k<3;k++){X[k]=(t.p[k][0]-x0)*s;Y[k]=(z1-t.p[k][2])*s;}
  float A=(X[1]-X[0])*(Y[2]-Y[0])-(X[2]-X[0])*(Y[1]-Y[0]);if(fabs(A)<1e-6)continue;
  int ax=std::max(0,(int)floor(std::min({X[0],X[1],X[2]}))),bx=std::min(W-1,(int)ceil(std::max({X[0],X[1],X[2]}))),ay=std::max(0,(int)floor(std::min({Y[0],Y[1],Y[2]}))),by=std::min(H-1,(int)ceil(std::max({Y[0],Y[1],Y[2]})));
  const Mip*m=nullptr;if(t.tex>=0){auto&L=T[t.tex];float ta=fabs((t.p[1][3]-t.p[0][3])*(t.p[2][4]-t.p[0][4])-(t.p[2][3]-t.p[0][3])*(t.p[1][4]-t.p[0][4]))*L[0].w*L[0].h;
   int l=std::clamp((int)lround(.5*log2(std::max(1.f,ta/(float)fabs(A)))),0,(int)L.size()-1);m=&L[l];}
  for(int y=ay;y<=by;y++)for(int x=ax;x<=bx;x++){float px=x+.5f,py=y+.5f;float b1=((px-X[0])*(Y[2]-Y[0])-(X[2]-X[0])*(py-Y[0]))/A,b2=((X[1]-X[0])*(py-Y[0])-(px-X[0])*(Y[1]-Y[0]))/A,b0=1-b1-b2;if(b0<-1e-4||b1<-1e-4||b2<-1e-4)continue;
   float h=b0*t.p[0][1]+b1*t.p[1][1]+b2*t.p[2][1];size_t i=size_t(y)*W+x;if(h<=Z[i])continue;float q[3]={t.r,t.g,t.b};
   if(m){float u=b0*t.p[0][3]+b1*t.p[1][3]+b2*t.p[2][3],w=b0*t.p[0][4]+b1*t.p[1][4]+b2*t.p[2][4];u-=floor(u);w-=floor(w);const float*e=&m->px[(std::min(m->h-1,int(w*m->h))*m->w+std::min(m->w-1,int(u*m->w)))*4];if(e[3]<.4f)continue;for(int j=0;j<3;j++)q[j]*=e[j]/e[3];}
   Z[i]=h;for(int j=0;j<3;j++)C[i*4+j]=std::clamp(q[j],0.f,255.f);C[i*4+3]=t.cls;}}
 f=fopen("z.bin","wb");fwrite(Z.data(),4,Z.size(),f);fclose(f);f=fopen("c.bin","wb");fwrite(C.data(),1,C.size(),f);fclose(f);}
