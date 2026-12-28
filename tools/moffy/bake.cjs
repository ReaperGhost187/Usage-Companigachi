// Offline material generator. Only the finished RGB565 and indexed textures go on the ESP32.
'use strict';
const fs=require('fs'), path=require('path');
const {sin,cos,atan2,hypot,sqrt,exp,abs,round,floor,min,max,PI}=Math;
let state=810358;
const random=()=>((state=(Math.imul(state,1664525)+1013904223)>>>0)/4294967296);
const clamp=(a,l=0,h=1)=>min(h,max(l,a));
const blend=(a,b,k)=>a.map((z,i)=>z+(b[i]-z)*clamp(k));
const bump=(x,y,w,h)=>exp(-((x/w)**2)- (y/h)**2);
const oval=(x,y,a,b)=>(hypot(x/a,y/b)-1)*min(a,b);
const rgb=c=>(clamp(round(c[0]*31/255),0,31)<<11)|(clamp(round(c[1]*63/255),0,63)<<5)|clamp(round(c[2]*31/255),0,31);
let bytes=0;
const out=['// Generated with bake.cjs.','namespace plush {'];
function array(name,bits,data){
  out.push('static const uint'+bits+'_t '+name+'[]={');
  for(let i=0;i<data.length;i+=24)out.push(data.slice(i,i+24).join(',')+',');
  out.push('};'); bytes+=data.length*bits/8;
}
const keys=[[76,170,255],[60,220,241],[64,232,176],[164,230,104],[255,212,99],[255,131,95],[255,95,143],[224,114,243],[142,122,255],[84,140,255]];
function wheel(u){
  let k=((u+2)%1)*keys.length, n=floor(k);
  return blend(keys[n],keys[(n+1)%keys.length],k-n);
}
array('spectrum',16,Array.from({length:256},(_,i)=>rgb(wheel(i/256))));

const S=4;
function patch(id,w,h,sdf,paint,fur=0,offset=0){
  const W=w*S,H=h*S,mask=new Uint8Array(W*H),color=new Float32Array(W*H*3);
  function put(k,c,light=0){
    mask[k]=1;
    for(let i=0;i<3;i++)color[k*3+i]=c[i]+(fur===2&&i==1?0:light);
  }
  for(let y=0;y<H;y++)for(let x=0;x<W;x++){
    const a=(x+.5)/S-w/2,b=(y+.5)/S-h/2,d=sdf(a,b);
    if(d<=0)put(y*W+x,paint(a,b,d));
  }
  if(fur){
    for(let i=0;i<4*w*h;i++){
      const x=(random()-.5)*w,y=(random()-.5)*h,d=sdf(x,y);
      if(d>0)continue;
      const col=paint(x,y,d), edge=clamp(1+d/9);
      let a=atan2(sdf(x,y+.5)-sdf(x,y-.5),sdf(x+.5,y)-sdf(x-.5,y));
      let base=PI/2+.23*sin(.23*x+.033*y)-.18*x/(w*.5);
      let th=base+edge*atan2(sin(a-base),cos(a-base))+(random()-.5)*.86;
      let len=1.5+random()*4.1,curv=(random()-.5)*.5,level=(random()+random()-1)*(fur==2?.208:47);
      const thick=random()<.44;
      for(let k=0;k<len*S;k++){
        const q=k/(len*S),u=round((x+w/2)*S+k*cos(th+q*curv)),v=round((y+h/2)*S+k*sin(th+q*curv));
        if(u<0||v<0||u>=W-1||v>=H)continue;
        const f=level+(.8*q-.34)*(fur==2?.095:20);
        put(v*W+u,col,f);
        if(thick&&q<.75)put(v*W+u+1,col,f);
      }
    }
  }
  const c=[],a=[];
  for(let y=0;y<h;y++)for(let x=0;x<w;x++){
    let p=[0,0,0],m=0;
    for(let dy=0;dy<S;dy++)for(let dx=0;dx<S;dx++){
      let k=(y*S+dy)*W+x*S+dx;
      if(!mask[k])continue;
      for(let j=0;j<3;j++)p[j]+=color[3*k+j];m++;
    }
    p=p.map(z=>z/max(1,m));
    if(fur==2){
      const lum=clamp(round(9+p[0]*10+(random()-.5)*.48),0,15);
      const band=clamp(round((p[1]+offset+12)*.53),0,63);
      c.push(m?(round(m*63/(S*S))<<10)|(band<<4)|lum:0);
    }else{
      c.push(rgb(p));a.push(round(m*255/(S*S)));
    }
  }
  array(id+'C',16,c);
  if(fur==2)out.push('constexpr Coat '+id+'={'+id+'C,'+w+','+h+'};');
  else{
    array(id+'A',8,a);
    const tup='{'+id+'C,'+id+'A,'+w+','+h+'}';
    out.push('constexpr Texture '+id+'={'+tup+','+tup+'};');
  }
}
// A pear-shaped body, with a continuous highlight over the left cheek.
function pear(x,y){
  const q=(y-7)/97, r=85+9*sin(q*1.8);
  return (Math.pow(Math.pow(abs(x)/r,2.45)+Math.pow(abs(q),2.45),1/2.45)-1)*80;
}
function shade(f,x,y,d,rim){
  const nx=f(x+.5,y)-f(x-.5,y),ny=f(x,y+.5)-f(x,y-.5);
  const q=clamp(1+d/rim)**1.4;
  return q*(-.27-.22*nx-.36*ny)+.19*clamp(1+d/5)**2+.028*sin(x*1.04+.33*y)+.024*cos(x*.83-y*.14);
}
patch('body',202,224,pear,(x,y,d)=>{
  const u=abs(x);
  const light=shade(pear,x,y,d,31)-.105*y/95-.10*x/85+.045
    -.27*bump(u-33,y+26,22,25)-.24*bump(u-26,y+60,20,9)
    -.33*bump(u-56,y+75,19,16)+.085*bump(x+13,y-33,61,43)-.04*bump(x,y-99,80,19);
  return [light,y-.0015*x*x+1.8*sin(x*.04)+.8*sin(.17*x+y*.05),0];
},2);
const arm=(x,y)=>oval(x,y,20.5,47);
patch('arm',58,108,arm,(x,y,d)=>[shade(arm,x,y,d,16)-.065-.17*x/22+.1*y/48,y,0],2,31);
const blue=[79,161,243];
const brow=(x,y)=>oval(x,y,19,7.7);
patch('brow',50,28,brow,(x,y,d)=>blend([23,75,152],[148,212,255],.52-.036*y+shade(brow,x,y,d,8)),1);
const foot=(x,y)=>oval(x,y,28,15);
patch('foot',67,44,foot,(x,y,d)=>blend([13,45,78],[73,202,220],.57+.28*y/15+shade(foot,x,y,d,18)),1);
for(const side of [-1,1]){
  function horn(x,y){
    const u=side*x,v=clamp((y+33)/62);
    return max(abs(u-(-6+15*sin(v*PI*1.09)))-2-16*v**.68,abs(y)-31.7);
  }
  patch(side===1?'rightHorn':'leftHorn',60,70,horn,(x,y,d)=>{
    const t=(y+33)/62,xx=side*x+6-15*sin(t*PI*1.09), r=2+16*t**.68;
    const phase=(t*5.5+side*x*.026*(t-.2)*3+.001*x*x);
    let l=.46-.31*xx/r*side+.22*cos(xx/r*2.4)-.21*t+.16*sin(PI*t);
    l-=.31*exp(-((phase-round(phase))**2)/.003);
    return blend([17,47,111],[132,204,255],l);
  });
}
patch('eye',48,50,(x,y)=>oval(x,y,22,23),(x,y,d)=>{
  const r=hypot(x,y),t=atan2(y,x);
  let c=blend([126,176,204],[255,255,254],.42-d/5-.017*y-.008*x);
  if(r<19){
    c=wheel(.04-(t+.4)/(2*PI));
    c=blend(c,[12,14,50],.16+clamp((r-16)/3)*.78+.11*sin(26*t)+.07*sin(52*t));
    c=blend([5,10,38],c,(r-10)/5);
    c=blend(c,[255,255,255],.76*bump(x+7,y+12,6,2.2)+.41*bump(x-5,y-13,5,2));
  }
  return c;
});
const star=(x,y)=>Math.sqrt(abs(x)/13)+Math.sqrt(abs(y)/14)-1.06;
patch('light',34,36,star,(x,y,d)=>blend([149,238,255],[255,255,255],-d*7+.27));
out.push('}');
fs.writeFileSync(path.resolve(__dirname,'../../firmware/UsageTracker/coat.h'),out.join('\n')+'\n');
console.log('Moffy texture bytes in flash',bytes);
