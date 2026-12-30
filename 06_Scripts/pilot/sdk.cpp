#include "udp1_4_parser.h"
#include <cassert>
#include <fstream>
using namespace hesai::lidar;
using Pt=LidarPointXYZI;
unsigned get(const unsigned char*b){unsigned v;memcpy(&v,b,4);return v;}
static unsigned table[256];
void crc(const unsigned char*p,int n){
 unsigned v=~0u;while(n--)v=(v<<8)^table[(v>>24)^*p++];assert(v==get(p));
}
static unsigned char img[720][1280][3];
int main(int argc,char**argv){
 for(unsigned i=0;i<256;i++){
  unsigned v=i<<24;for(int j=0;j<8;j++)v=(v<<1)^((v>>31)*0x04c11db7u);
  table[i]=v;
 }
 FILE* out=popen(argv[1],"w");
 static Udp1_4Parser<Pt> sdk("OT128");
 sdk.LoadCorrectionFile("angles.csv"); sdk.LoadFiretimesFile("fire.csv");
 assert(sdk.isSetCorrectionSucc() && sdk.isSetFiretimeSucc());
 LidarDecodedFrame<Pt> f(902,256);f.fParam.rotation_flag=10240;f.fParam.firetimes_flag=true;f.fParam.distance_correction_flag=false;
 std::ifstream in("OT128.pcap",std::ios::binary);in.seekg(24);
 unsigned char b[880];long total=0;
 for(int k=0;k<900;k++){
  int valid=0;memset(img,0,sizeof img);
  for(int j=0;j<900;j++){
   assert(in.read((char*)b,880));assert(get(b+8)==864&&get(b+12)==864&&get(b+58)==0x0401ffee);
   assert(get(b+4)==unsigned(k%10*100000+(j*100000+50000)/900));
   assert(get(b)==1797897600u+k/10);
   assert(get(b+872)==unsigned(k*900+j));crc(b+70,772);crc(b+846,30);
   assert(b[70]+256*b[71]==j*40 && b[456]+256*b[457]==j*40+20);
   unsigned sum=0;for(int m=30;m<50;m+=2)sum+=b[m]*256+b[m+1];
   while(sum>65535)sum=(sum&65535)+(sum>>16);assert(sum==65535);
   UdpPacket packet(b+58,822);
   assert(!sdk.DecodePacket(f,packet,j));
   if(f.scan_complete){assert(j==0);assert(!sdk.DecodePacket(f,packet,j));}
   assert(!sdk.ComputeXYZI(f,j));assert(f.valid_points[j]==256);
   for(int i=0;i<256;i++){
    auto &p=f.points[j*256+i];float d=sqrtf(p.x*p.x+p.y*p.y+p.z*p.z);
    int l=72+(i/128)*386+3*(i%128);assert(fabs(d-.004*(b[l]+256*b[l+1]))<.0002);
    if(d==0)continue;
    valid++;float depth=-p.y-.032f*p.z;if(depth<.3)continue;
    int x=640-790*p.x/depth,y=360-790*(p.z-.032f*p.y)/depth;
    if(x<0||x>=1278||y<0||y>=718)continue;
    float t=fminf(d/200,1),scale=.65+.35*fminf(p.intensity/85.f,1);
    unsigned char color[3]={ (unsigned char)((248-205*t)*scale),(unsigned char)((143+110*sinf(3.14*t))*scale),(unsigned char)((44+210*t)*scale)};
    for(int m=y;m<y+2;m++)for(int n=x;n<x+2;n++)memcpy(img[m][n],color,3);
   
   }
  }
  assert(fwrite(img,1,sizeof img,out)==sizeof img);total+=valid;f.packet_num=0;
  if(k%100==0)printf("%d %d %.6f\n",k,valid,f.frame_end_timestamp);
 }
 assert(pclose(out)==0);printf("points %ld\n",total);
}
