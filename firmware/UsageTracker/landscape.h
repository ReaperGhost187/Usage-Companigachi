#pragma once
// Included in pulse.cpp, inside namespace pulse. The scene touches only the
// interior of the dial. All scratch storage is bounded, even during a zoom.
namespace cascades {
constexpr int top=89, bottom=265, shore=218, radius=193;
struct View {
  Color* p;
  uint8_t left[bottom-top+1];
  explicit View(Color* pixels):p(pixels){
    for(int y=top;y<=bottom;y++)
      left[y-top]=uint8_t(240-int(sqrtf(float(radius*radius-(y-240)*(y-240)))));
  }
  void put(int x,int y,Color c,int a=255) const {
    if(y<top||y>bottom||x<left[y-top]||x>480-left[y-top])return;
    over(p[y*480+x],c,a);
  }
  void span(int x,int y,int w,Color c,int a=255) const {
    if(y<top||y>bottom)return;
    int l=left[y-top],end=lo(x+w,481-l);
    for(int i=hi(x,l);i<end;i++)over(p[y*480+i],c,a);
  }
  void feather(int opacity,const Color* backdrop) const {
    for(int y=top;y<=bottom;y++){
      int l=left[y-top],r=480-l;
      int a=ir(opacity*ramp(y,top,top+24)*(1-ramp(y,shore+10,bottom)));
      Color* row=p+y*480;
      const Color* base=backdrop?backdrop+y*480:nullptr;
      if(a<255)for(int x=l+31;x<=r-31;x++)row[x]=mix(base?base[x]:bg,row[x],a);
      for(int i=0;i<31;i++){
        int k=(a*i*i*(93-2*i)) / (31*31*31);
        row[l+i]=mix(base?base[l+i]:bg,row[l+i],k);
        row[r-i]=mix(base?base[r-i]:bg,row[r-i],k);
      }
    }
  }
};

// The same seed in every frame keeps the fine ridges and boughs still.
static unsigned noise(unsigned seed){
  seed=seed*1664525u+1013904223u;
  seed^=seed>>16;
  return (seed*2654435769u)>>24;
}
static void cedar(const View& v,int x,int base,int height,Color c){
  for(int y=0;y<height;y++){
    int width=1+y/5;
    int branch=(y*35/height)%6;
    int l=(width*(branch+4)+int(noise(7*x+y)%11))/10;
    int r=(width*(branch+4)+int(noise(3*x+y)%11))/10;
    v.span(x-l,base-height+y,1+l+r,c);
    if(l>2)v.span(x-l-1,base-height+y+1,2,c,164);
    if(r>2)v.span(x+r,base-height+y+1,2,c,164);
  }
}

struct Point {int x,y;};
template<int N>
static void range(const View& v,const Point (&points)[N],Color light,Color shade,bool snow){
  for(int i=1;i<N;i++){
    Point a=points[i-1],b=points[i];
    bool lit=a.y<b.y;
    Color ridge=lit?light:shade;
    Color cap=lit?rgb(135,172,205):rgb(74,116,157);
    for(int x=a.x;x<b.x;x++){
      int y=a.y+(b.y-a.y)*(x-a.x)/(b.x-a.x)+int(noise(x/3)%3)-1;
      int n=snow?lo(shore-y,hi(0,(169-y)/2+int(noise(x)%5)-2)):0;
      v.put(x,y-1,n?cap:ridge,105);
      for(int j=y;j<y+n;j++)v.put(x,j,cap);
      for(int j=y+n;j<shore;j++)v.put(x,j,ridge);
    }
  }
}
} // namespace cascades

static void landscape(uint16_t* p,uint32_t ms,uint16_t tint,int opacity=255,const Color* backdrop=nullptr){
  using namespace cascades;
  if(opacity<4)return;
  View v(p);
  float t=(ms%3600000U)*.001f;
  Color horizon=mix(rgb(55,106,154),tint,63);
  Color aurora=mix(rgb(49,227,196),tint,55);
  Color veil=mix(rgb(80,111,214),tint,76);
  for(int y=top;y<=bottom;y++){
    int l=v.left[y-top];
    Color c=y<shore?mix(rgb(12,19,48),horizon,alpha(ramp(y,103,204))):
                      mix(rgb(40,91,127),bg,alpha(ramp(y,shore,bottom)));
    Color* row=p+y*480;
    for(int x=l;x<=480-l;x++)row[x]=c;
  }
  // Shifting folds of light. The narrow luminous edge trails off upward.
  for(int x=70;x<=410;x++){
    float wave=sinf(.030f*x+.49f*t);
    float fold=sinf(.071f*x-.34f*t);
    int edge=ir(142+11*wave+5*fold+6*sinf(.017f*x-.59f*t));
    int strength=ir(62+18*fold+17*wave+14*sinf(.39f*x+.7f*t));
    for(int y=hi(top,edge-43);y<=edge+8;y++){
      int d=edge-y;
      int k=d<0?strength*(8+d)/8:strength*(43-d)*(43-d)/1849;
      v.put(x,y,d>19?veil:aurora,k);
    }
  }
  for(int i=1;i<=75;i++){
    int x=94+(noise(i)*292)/256,y=96+noise(i+119)*70/256;
    int a=ir(125+82*sinf(t*(1.3f+.27f*(i%6))+i*4.f));
    v.put(x,y,ink,a);
    if(i%8==1){
      v.put(x-1,y,ink,a/3);v.put(x+1,y,ink,a/3);
      v.put(x,y-1,ink,a/2);v.put(x,y+1,ink,a/2);
    }
  }
  // The crescent leaves the sky visible through its dark limb.
  for(int y=-24;y<=24;y++)for(int x=-24;x<=24;x++){
    int d=x*x+y*y;
    if(d>=576)continue;
    v.put(341+x,130+y,rgb(166,220,255),(576-d)*(576-d)/7100);
    if(d>144)continue;
    float u=x-4.8f,w=y+3.6f;
    float k=sat(11.5f-sqrtf(float(d)))*sat(sqrtf(u*u+w*w)-9.6f);
    v.put(341+x,130+y,rgb(235,247,255),alpha(k));
  }
  constexpr Point peaks[]={{46,171},{78,161},{93,171},{124,144},{140,161},
    {145,158},{164,174},{193,153},{248,180},{293,157},{318,175},{336,166},
    {343,168},{364,149},{384,168},{394,162},{434,183}};
  constexpr Point hills[]={{46,186},{73,174},{84,178},{95,176},{123,190},
    {137,182},{154,188},{173,178},{227,204},{312,191},{335,183},{353,192},
    {374,178},{398,186},{434,162}};
  range(v,peaks,rgb(44,70,111),rgb(59,93,136),true);
  range(v,hills,rgb(26,46,78),rgb(29,52,86),false);
  // A receding treeline with a few distant lights at the water's edge.
  for(int x=47;x<=433;x++){
    int side=x>240?x-240:240-x;
    int rise=hi(0,side-68)/6+int(noise(x)%6);
    for(int y=shore-rise;y<shore;y++)v.put(x,y,rgb(14,32,54));
    if(side>90&&side<147&&noise(x+194)<41){
      v.span(x,shore-3,2,rgb(255,200,133),209);
      v.put(x,shore-4,ink,130);
    }
  }
  for(int i=0;i<119;i++){
    int x=64+(noise(i+45)*351)/256,y=shore+noise(i+92)%39;
    float wave=sinf(t*2.4f+i*7.1f);
    bool glint=x>=326&&x<=355;
    v.span(x+ir(wave*2),y,2+(i%11),glint?ink:aurora,ir((glint?80:34)*(1+.66f*wave)));
  }
  for(int side=-1;side<=1;side+=2){
    for(int i=0;i<14;i++){
      int x=240+side*(110+i*6),base=226+i;
      cedar(v,x,base,15+i+int(noise(x)%18),rgb(13,26,43));
    }
    for(int i=0;i<5;i++){
      int x=240+side*(123+i*14);
      cedar(v,x,240+i*4,37+i*6+int(noise(x)%23),bg);
    }
  }
  v.feather(opacity,backdrop);
}
