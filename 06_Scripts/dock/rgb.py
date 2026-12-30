from common import *
import moderngl as gl
ctx=gl.create_standalone_context(backend='egl')
fb=ctx.simple_framebuffer((1280,720),components=4,samples=4)
dst=ctx.simple_framebuffer((1280,720),components=4)
fb.use()
bg=ctx.program(vertex_shader="""#version 330
out vec2 uv;
void main(){uv=vec2((gl_VertexID<<1)&2,gl_VertexID&2);gl_Position=vec4(uv*2.-1.,0.,1.);}
""",fragment_shader="""#version 330
uniform sampler2D img;in vec2 uv;out vec4 c;void main(){c=texture(img,uv);}
""")
quad=ctx.vertex_array(bg,[])
p=ctx.program(vertex_shader="""#version 330
in vec3 pos,norm,col;out vec3 N,C,P;
uniform mat4 view,model;
uniform bool shadow;
void main(){
 vec4 X=model*vec4(pos,1.);
 N=mat3(model)*norm;C=col;P=pos;
 if(shadow){X.xy+=vec2(.39,-.38)*X.z;X.z=-.01;}
 vec4 v=view*X;
 gl_Position=vec4(v.x*1.111111,v.y*1.975309,v.z-.2,v.z);
}
""",fragment_shader="""#version 330
in vec3 N,C,P;out vec4 color;
uniform bool shadow;
void main(){
 if(shadow){color=vec4(.045,.065,.095,.36);return;}
 vec3 n=normalize(N);
 float k=max(0.,dot(n,normalize(vec3(-.39,.38,1.))));
 float spec=pow(max(0.,dot(n,normalize(vec3(-1.4,.38,1.)))),32.);
 vec3 b=C*(vec3(.55,.59,.64)+.16*n.z+.4*k)+.11*spec;
 color=vec4(mix(b,vec3(.76,.84,.9),.00045*gl_FragCoord.w / (gl_FragCoord.w*gl_FragCoord.w)),1.);
}
""")
ctx.blend_func=gl.SRC_ALPHA,gl.ONE_MINUS_SRC_ALPHA
for f,z in jobs():
 if (f/'rgb.mp4').exists():continue
 while not (f/'plate.png').exists():time.sleep(1)
 print(f,time.time())
 tex=ctx.texture((1280,720),3,Image.open(f/'plate.png').convert('RGB').tobytes());tex.use()
 mesh=np.load(f/'plane.npz');v=mesh['v'];idx=mesh['f'];tri=v[idx]
 n=np.cross(tri[:,1]-tri[:,0],tri[:,2]-tri[:,0])
 n/=np.maximum(np.linalg.norm(n,axis=1,keepdims=True),1e-12)
 vn=np.zeros_like(v)
 for i in range(3):np.add.at(vn,idx[:,i],n)
 vn/=np.maximum(np.linalg.norm(vn,axis=1,keepdims=True),1e-12)
 normals=vn[idx]
 normals=np.where((normals*n[:,None]).sum(2,keepdims=True)>.79,normals,n[:,None])
 palette=np.array([[.91,.93,.96],[.68,.74,.81],[.045,.24,.32],[.44,.51,.56],[.055,.067,.086],[.8,.83,.85]],'f')
 colors=palette[np.load(f/'idx.npy')%6]
 buf=ctx.buffer(np.concatenate((tri,normals,np.broadcast_to(colors[:,None],tri.shape)),axis=2).astype('f'))
 vao=ctx.vertex_array(p,[(buf,'3f 3f 3f','pos','norm','col')])
 p['view'].write((np.array(z['lidar_to_camera'])@np.linalg.inv(z['lidar_to_stand'])).T.astype('f').tobytes())
 enc=encoder(f/'rgb.tmp.mp4')
 for it in z['frames']:
  k=it['frame'];x,y,h=it['stand_pose']
  M=np.eye(4,dtype='f');M[:3,:3]=rot(h);M[:2,3]=x,y
  p['model'].write(M.T.tobytes())
  fb.use();fb.clear();ctx.disable(gl.DEPTH_TEST|gl.BLEND);quad.render(vertices=3)
  ctx.enable(gl.DEPTH_TEST|gl.BLEND);p['shadow']=True;vao.render()
  ctx.disable(gl.BLEND);p['shadow']=False;vao.render()
  ctx.copy_framebuffer(dst,fb);pic=dst.read(components=3)
  if k in (0,450,899):Image.frombytes('RGB',(1280,720),pic).save(f/f'rgb{k}.png')
  enc.stdin.write(pic)
 enc.stdin.close();assert enc.wait()==0
 (f/'rgb.tmp.mp4').rename(f/'rgb.mp4')
 vao.release();buf.release();tex.release()
