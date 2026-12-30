#include <stdint.h>
#include <string.h>
#include <math.h>
typedef unsigned char U;
static uint32_t table[256];
void init(){
 for(unsigned i=0;i<256;i++){
  unsigned v=i<<24;
  for(int j=0;j<8;j++)v=(v<<1)^((v>>31)*0x04c11db7u);
  table[i]=v;
 }
}
void crc(U*p,int n){
 unsigned v=~0u;
 while(n--)v=(v<<8)^table[(v>>24)^*p++];
 memcpy(p,&v,4);
}
void put(U*p,unsigned x){memcpy(p,&x,4);}
void pack(U*buf,U*refl,float*dist,int k){
 for(int j=0;j<900;j++){
  U*p=buf+j*880;unsigned us=(j*100000+50000)/900+(k%10)*100000,sec=1797897600+k/10;
  put(p,sec);put(p+4,us);put(p+8,864);put(p+12,864);
  p+=16;memcpy(p,(U[]){0xff,255,255,255,255,255,2,0,0,0,0,1,8,0,69,0,3,82,0,0,64,0,64,17,0,0,192,168,1,201,192,168,1,100,9,64,9,64,3,62,0,0},42);
  unsigned sum=0;for(int i=14;i<34;i+=2)sum+=p[i]*256+p[i+1];sum=(sum&65535)+(sum>>16);sum=(sum&65535)+(sum>>16);p[24]=~sum>>8;p[25]=~sum;
  p+=42;memcpy(p,(U[]){238,255,1,4,0,0,128,2,1,4,2,1},12);
  for(int h=0;h<2;h++){
   int a=2*j+h;U*q=p+12+386*h;q[0]=a*20;q[1]=a*20>>8;q+=2;
   for(int i=0;i<128;i++,q+=3){
    int l=128*a+i;float d=dist[l];if(d<.3f||d>230)continue;
    int r=(int)(d*250+.5f);q[0]=r;q[1]=r>>8;q[2]=refl[l];
   }
  }
  crc(p+12,772);p+=788;
  p[10]=16;p[11]=2;p[12]=0x33;p[13]=88;p[14]=2;p[17]=sec>>24;p[18]=sec>>16;p[19]=sec>>8;p[20]=sec;
  put(p+21,us);p[25]=0x42;put(p+26,k*900+j);crc(p,30);
 }
}
