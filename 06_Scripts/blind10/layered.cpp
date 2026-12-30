#include <algorithm>
#include <cmath>
#include <cstdint>
#include <vector>
#include <numeric>
#include <array>
using namespace std;
struct V {
 double x,y,z;
 double operator[](int i) const{return i==0?x:i==1?y:z;}
 V operator-(V b)const{return{x-b.x,y-b.y,z-b.z};}
 V cross(V b)const{return{y*b.z-z*b.y,z*b.x-x*b.z,x*b.y-y*b.x};}
 double dot(V b)const{return x*b.x+y*b.y+z*b.z;}
};
V vec(const float*x){return{x[0],x[1],x[2]};}
struct Face{V a,e,h,center,normal;int mat;};
struct Box {double lo[3],hi[3];int l,r,beg,end;};
struct Scene {
 vector<Face> faces;
 vector<int> ids;
 vector<Box> nodes;
 const float *uv;
 const int *size;
 const uint8_t*const* alpha;
 int build(int b,int e){
  Box n={{1e6,1e6,1e6},{-1e6,-1e6,-1e6},-1,-1,b,e};int k=nodes.size();nodes.push_back(n);
  for(int i=b;i<e;i++){const auto& f=faces[ids[i]];
   for(int j=0;j<3;j++){double a=f.a[j],c=a+f.e[j],d=a+f.h[j];n.lo[j]=min({n.lo[j],a,c,d});n.hi[j]=max({n.hi[j],a,c,d});}}
  if(e-b>6){int ax=0;
   for(int j=1;j<3;j++)if(n.hi[j]-n.lo[j]>n.hi[ax]-n.lo[ax])ax=j;
   int m=(b+e)/2; nth_element(ids.begin()+b,ids.begin()+m,ids.begin()+e,[&](int i,int j){return faces[i].center[ax]<faces[j].center[ax];});
   n.l=build(b,m);n.r=build(m,e);}
  nodes[k]=n;return k;
 }
 void hit(int k,const V&o,const V&d,const V&inv,double &best,int &idx) const{
  auto& n=nodes[k];double a=0,b=best;
  for(int j=0;j<3;j++){
   double l=(n.lo[j]-o[j])*inv[j],r=(n.hi[j]-o[j])*inv[j];if(l>r)swap(l,r);
   a=max(a,l);b=min(b,r);if(a>b)return;}
  if(n.l>=0){hit(n.l,o,d,inv,best,idx);hit(n.r,o,d,inv,best,idx);return;}
  for(int i=n.beg;i<n.end;i++){
   int f=ids[i];auto &m=faces[f];V p=d.cross(m.h);double de=m.e.dot(p);if(abs(de)<1e-13)continue;
   V t=o-m.a;double u=t.dot(p)/de;if(u<0||u>1)continue;
   V q=t.cross(m.e);double v=q.dot(d)/de;if(v<0||v+u>1)continue;
   double x=q.dot(m.h)/de;if(x<0||x>=best)continue;
   if(alpha[m.mat]){
    const float* tex=uv+6*f;double s=(1-u-v)*tex[0]+u*tex[2]+v*tex[4],y=(1-u-v)*tex[1]+u*tex[3]+v*tex[5];
    int w=size[2*m.mat],h=size[2*m.mat+1];
    if(alpha[m.mat][min(h-1,int(h*(y-floor(y))))*w+min(w-1,int(w*(s-floor(s))))]<128)continue;
   }
   best=x;idx=f;
  }
 }
};
extern "C" void trace(int count,const float*verts,const int*tris,const int*mat,const float*uv,const int*size,const uint8_t*const*alpha,const float*origin,int num,const float*dirs,float*dist,int*idx,float*inc){
 Scene sc;sc.uv=uv;sc.size=size;sc.alpha=alpha;sc.faces.reserve(count);
 for(int i=0;i<count;i++){
  V a=vec(verts+3*tris[3*i]),b=vec(verts+3*tris[3*i+1]),c=vec(verts+3*tris[3*i+2]);
  sc.faces.push_back({a,b-a,c-a,{a.x+b.x+c.x,a.y+b.y+c.y,a.z+b.z+c.z},(b-a).cross(c-a),mat[i]});}
 sc.ids.resize(count);iota(sc.ids.begin(),sc.ids.end(),0);sc.build(0,count);
 V o=vec(origin);
 for(int i=0;i<num;i++){
  V d=vec(dirs+3*i),inv={1/d.x,1/d.y,1/d.z};double t=231;int f=-1;sc.hit(0,o,d,inv,t,f);
  idx[i]=f;dist[i]=t;inc[i]=0;if(f>=0){V n=sc.faces[f].normal;inc[i]=abs(d.dot(n))/sqrt(n.dot(n));}
 }
}
