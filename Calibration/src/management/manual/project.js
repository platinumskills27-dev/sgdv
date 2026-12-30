"use strict";
// Equivalent to vision.plane with origin_px = [0, 0]. Pixel (0, 0) is a pixel centre.
// The horizontal forward-left-up axes map (f,l,-h) to lidar (l,-f,-h).
function groundPlane(){
  const m=presets.fleet30, [u,v]=m.K;
  const h=m.nominal_height_m-m.marking_height_m;
  const [a,b,c]=presets.sensors.T_camera_from_lidar.slice(0,3)
    .map(r=>[-r[1],r[0],r[3]-h*r[2]]);
  const row=(r,k)=>r.map((value,i)=>value*k[0]+(k[1]-.5)*c[i]);
  const H=[row(a,[u[0],u[2]]),row(b,[v[1],v[2]]),c];
  function camera([f,l]){
    const [x,y,w]=H.map(q=>q[0]*f+q[1]*l+q[2]);
    requireValue(w>0 && Number.isFinite(x/w) && Number.isFinite(y/w),'投影位置超出相机前方的可见范围。');
    return [x/w,y/w];
  }
  function ground([x,y]){
    const [[p,q,r],[s,t,u]]=H.slice(0,2).map((row,j)=>row.map((v,k)=>v-[x,y][j]*c[k]));
    const det=p*t-s*q;
    requireValue(Math.abs(det)>1e-7,'点过于接近地平线。');
    const point=[(q*u-r*t)/det,(s*r-p*u)/det];
    camera(point);
    return point;
  }
  return {camera,ground};
}
const plane=groundPlane();
function projectLayout(points,rows,w,h){
  if(!points.O||!points.X)return null;
  if(w!==presets.fleet30.image_size[0]||h!==presets.fleet30.image_size[1])
    return {issue:'尺寸与相机标定不符。仅保存像素点，不作米制投影。'};
  try{
    const [a,b]=plane.ground(points.O),[c,d]=plane.ground(points.X);
    const span=Math.hypot(c-a,d-b);
    requireValue(span>0.01 && c>a,'方向点 X 应沿中心线远离航站楼，且与 O 分开。');
    const cs=(c-a)/span,sn=(d-b)/span;
    const at=(x,y)=>plane.camera([a+cs*x-sn*y,b+sn*x+cs*y]);
    const stops=rows.map(r=>({id:r.id,ends:r.y_range_m.map(y=>at(r.x_m,y))}));
    const pair=[...stops[0].ends].sort((p,q)=>p[0]-q[0]);
    const residuals={};
    for(const [i,key] of ['A','B'].entries()){
      if(points[key])residuals[key]=Math.hypot(points[key][0]-pair[i][0],points[key][1]-pair[i][1]);
    }
    return {stops,span_m:span,endpoint_residual_px:residuals,
            axis:[points.O,at(Math.max(span,rows.at(-1).x_m+1),0)]};
  }catch(e){return {issue:e.message};}
}
