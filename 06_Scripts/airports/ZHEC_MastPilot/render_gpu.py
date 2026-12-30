from pathlib import Path
import numpy as np, moderngl as gl,sys,os,json,subprocess as sp,time
from PIL import Image
root=Path('/dev/shm/ZHEC_MastPilot_20261228')
id=os.environ['ID'];q=root/id;out=root/'work'/id;static=root/'static'
gt=json.load(open(out/'gt.json'));cfg=json.load(open(root/'mounts.json'))[gt['stand']]
air=static/gt['model'];static=static/gt['stand']
W,H=4096,3000;U,V=4352,3200
ctx=gl.create_standalone_context(require=430,backend='egl')
print(ctx.info['GL_RENDERER'],flush=True)
def tex(name):
 im=Image.open((air if name=='livery.png' else static)/name).convert('RGB')
 t=ctx.texture(im.size,3,im.tobytes())
 t.build_mipmaps();t.anisotropy=8;return t
bg=tex('background.png')
paint=tex('livery.png')
data=np.load(air/'air.npz')
sun=np.load(static/'sun.npy');sun=sun/np.linalg.norm(sun)
lightx=np.cross(sun,[0,0,1]);lightx/=np.linalg.norm(lightx)
lighty=np.cross(sun,lightx);lm=np.array([lightx,lighty,-sun])/58
vbo=ctx.buffer(data['vbo'].tobytes())
depth=ctx.texture((U,V),1,np.load(static/'depth.npy').tobytes(),dtype='f4');depth.filter=(gl.NEAREST,gl.NEAREST)
T=np.array(cfg['T_camera_from_stand']);K=np.array(cfg['camera']['K']);center=np.array(cfg['position_in_stand_m']['camera'])
def mat(p,k,m):p[k].write(m.T.astype('f').tobytes())
def prog(vs,fs):
 return ctx.program(vertex_shader='#version 430\n'+vs,fragment_shader='#version 430\n'+fs)
sprog=prog('''in vec3 pos; uniform mat3 lm,rot; void main(){gl_Position=vec4(lm*rot*(pos-vec3(30,0,6)),1);}''','''void main(){}''')
shadow=ctx.depth_texture((3072,3072));shadow.repeat_x=shadow.repeat_y=False;shadow.compare_func='<='
sf=ctx.framebuffer(depth_attachment=shadow)
svao=ctx.vertex_array(sprog,[(vbo,'3f 24x','pos')])
mat(sprog,'lm',lm)
common='''
uniform mat3 lm;
uniform vec3 org;
uniform sampler2DShadow shadowMap;
uniform sampler2D geom;
float visibility(vec3 p, float bias){
 vec3 uvw=lm*(p-org)*0.5+0.5;
 if(any(greaterThan(abs(uvw.xy-0.5),vec2(.499))))return 1.;
 uvw.z-=bias;float sum=0.;
 for(int i=-1;i<=1;i++)for(int j=-1;j<=1;j++)
  sum+=texture(shadowMap,uvw+vec3(float(i)*.00035,float(j)*.00035,0));
 return sum/9.;
}
'''
ap=prog('''
in vec3 pos;in vec3 norm;in vec2 uv;in float material;
uniform mat4 view;uniform vec3 origin;uniform mat3 rot;
uniform vec4 lens;out vec2 coord;out vec3 world,n;flat out int code;
void main(){
 world=origin+rot*pos;n=rot*norm;coord=vec2(uv.x,1.-uv.y);code=int(material+.5);
 vec3 cam=(view*vec4(world,1)).xyz;
 vec2 clip=2.*(lens.xy*cam.xy+lens.zw*cam.z)/vec2(4352,3200)-cam.z;
 gl_Position=vec4(clip,cam.z*1.00004-.10,cam.z);
}''',common+'''
in vec2 coord;in vec3 world,n;flat in int code;uniform vec3 light,eye;
uniform sampler2D paint;uniform vec3 colors[6];out vec4 frag;
void main(){
 float z=1./gl_FragCoord.w;
 if(z>texelFetch(geom,ivec2(gl_FragCoord.xy),0).r+0.005)discard;
 vec3 N=normalize(n);vec3 V=normalize(eye-world);
 vec3 base=colors[clamp(code,0,5)];
 if(code==0)base=pow(texture(paint,coord).rgb,vec3(2.2));
 if(code==1 && '''+('true' if gt['model']=='B757-200F' else 'false')+''')base=mix(vec3(.002263,.03423,.116576),colors[1],clamp((world.z-3.50030136)/.16,0.,1.));
 float facing=max(0.,dot(light,N));
 float vis=visibility(world+N*.023,.00023);
 vec3 amb=mix(vec3(.24,.246,.256),vec3(.53,.615,.745),N.z*.5+.5);
 float occ=smoothstep(0.,2.,world.z);
 vec3 col=base*(amb*(.55+.45*occ)+vec3(1.35,1.28,1.16)*facing*vis);
 vec3 H=normalize(V+light);
 float glaze=pow(max(0.,dot(H,N)),60.)*vis*.18;
 float fres=pow(1.-clamp(dot(V,N),0.,1.),4.)*.045;
 col+=vec3(glaze+fres);
 col=pow(col/(.67+col),vec3(.455));
 col=mix(col,vec3(.66,.73,.83),clamp(z*.00073,0.,.2));
 frag=vec4(col,1.);
}''')
mat(ap,'view',T);mat(ap,'lm',lm)
ap['lens'].value=(K[0,0],K[1,1],K[0,2]+128.5,K[1,2]+100.5)
ap['paint']=1;ap['geom']=2;ap['shadowMap']=3;ap['eye'].value=tuple(center);ap['light'].value=tuple(sun)
ap['colors'].write(data['colors'][:,:3].copy().astype('f').tobytes())
av=ctx.vertex_array(ap,[(vbo,'3f 3f 2f 1f','pos','norm','uv','material')])
quad='''out vec2 st;void main(){st=vec2((gl_VertexID<<1)&2,gl_VertexID&2);gl_Position=vec4(st*2.-1.,0,1);}'''
bp=prog(quad,common+'''
in vec2 st;uniform sampler2D bg;uniform vec3 eye;uniform mat3 back;out vec4 frag;
void main(){
 vec3 c=texture(bg,st).rgb;
 float z=texture(geom,st).r;
 if(z<230.){
  vec3 p=eye+z*back*vec3(gl_FragCoord.xy,1.);
  if(p.z<16. && p.z>-.2){
   float shadow=visibility(p,.00005);
   c*=mix(vec3(.615,.649,.705),vec3(1.),shadow);
  }
 }
 frag=vec4(c,1.);
}''')
bp['bg']=0;bp['geom']=2;bp['shadowMap']=3;bp['eye'].value=tuple(center)
Kg=K.copy();Kg[:2,2]+=[128.5,100.5]
mat(bp,'lm',lm);mat(bp,'back',np.linalg.inv(T[:3,:3])@np.linalg.inv(Kg))
bv=ctx.vertex_array(bp,[])
rp=prog(quad,'''in vec2 st;uniform sampler2D renderTex;uniform vec4 lens;uniform vec2 coeff;out vec4 frag;
void main(){
 vec2 p=(gl_FragCoord.xy-.5-lens.zw)/lens.xy;vec2 x=p;
 for(int j=0;j<5;j++){float d=dot(x,x);x=p/(1.+coeff.x*d+coeff.y*d*d);}
 vec2 t=(lens.xy*x+lens.zw+vec2(128.5,100.5))/vec2(4352,3200);
 frag=texture(renderTex,t);
}''')
rp['lens'].value=(K[0,0],K[1,1],K[0,2],K[1,2]);rp['coeff'].value=tuple(cfg['camera']['distortion'][:2]);rp['renderTex']=4
rv=ctx.vertex_array(rp,[])
ms=ctx.simple_framebuffer((U,V),components=4,samples=4)
color=ctx.texture((U,V),4)
resolve=ctx.framebuffer([color])
result=ctx.framebuffer([ctx.texture((W,H),4)])
bg.use(0);paint.use(1);depth.use(2);shadow.use(3);color.use(4)
def frame(k):
 x,y,h=gt['frames'][k]['stand_pose'];c,s=np.cos(h),np.sin(h)
 rot=np.array([[c,-s,0],[s,c,0],[0,0,1]])
 org=tuple(np.array([x,y,0])+rot@[30.,0,6])
 mat(sprog,'rot',rot);mat(ap,'rot',rot);ap['origin'].value=(x,y,0);ap['org'].value=org;bp['org'].value=org
 sf.use();sf.clear(depth=1);ctx.enable(gl.DEPTH_TEST);svao.render()
 ms.use();ms.clear(depth=1);ctx.disable(gl.DEPTH_TEST);bv.render(vertices=3)
 ctx.enable(gl.DEPTH_TEST);av.render()
 ctx.copy_framebuffer(resolve,ms)
 result.use();ctx.disable(gl.DEPTH_TEST);rv.render(vertices=3)
 return result.read(components=3,alignment=1)
if 'TEST' in os.environ:
 for k in (0,150,450,720,899):
  img=Image.frombytes('RGB',(W,H),frame(k));img.thumbnail((984,720));img.save(q/f'view{k}.jpg',quality=95)
else:
 exe=next(Path('02_Tools/vdpk/imageio_ffmpeg/binaries').glob('ffmpeg-linux*'))
 cmd=[str(exe),'-nostdin','-v','error','-y','-f','rawvideo','-pix_fmt','rgb24','-s','4096x3000','-r','10','-i','-','-vf','format=yuv420p','-c:v','libx264','-preset','veryfast','-threads','10','-crf','16','-g','50','-movflags','+faststart',str(out/'rgb.mp4')]
 start=time.time()
 with sp.Popen(cmd,stdin=sp.PIPE) as enc:
  for k in range(900):
   enc.stdin.write(frame(k))
   if k%50==0:print(k,time.time()-start,flush=True)
  enc.stdin.close()
  assert enc.wait()==0
