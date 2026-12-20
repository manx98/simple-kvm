// Offline prototype router; candidate only. Native CAD DRC is mandatory.
#include <bits/stdc++.h>
using namespace std;
const int S=5, ID[]={1,2,15,16}, RAD=24, GAP=12, INF=1e9;
struct P{double x,y,w,h; int net,mask,escape;};
struct T{int net,z,w,x,y,u,v;};
struct V{int net,x,y;};
int W,H,wx,hy,NN,L;vector<P> pads;vector<T> tracks;vector<V> vias;
double seg(double x,double y,double a,double b,double u,double v){
 double dx=u-a,dy=v-b,h=dx*dx+dy*dy;
 double t=h?clamp(((x-a)*dx+(y-b)*dy)/h,0.,1.):0.;
 return hypot(x-a-t*dx,y-b-t*dy);
}
int I(int x,int y,int z){return (z*H+y)*W+x;}
void stamp(vector<unsigned char>& m,int mask,double x,double y,double u,double v,double margin,function<bool(int,int)> hit){
 for(int z=0;z<L;z++)if(mask&(1<<z))
 for(int j=max(0,int(floor((min(y,v)-margin)/S)));j<=min(H-1,int(ceil((max(y,v)+margin)/S)));j++)
 for(int i=max(0,int(floor((min(x,u)-margin)/S)));i<=min(W-1,int(ceil((max(x,u)+margin)/S)));i++)
  if(hit(i*S,j*S))m[I(i,j,z)]=1;
}
vector<unsigned char> obstacles(int net,int w,int clr){
 vector<unsigned char> m(NN,0);
 for(auto p:pads)if(p.net!=net) {
  double l=p.x-p.w/2,r=p.x+p.w/2,b=p.y-p.h/2,t=p.y+p.h/2;
  stamp(m,p.mask,l,b,r,t,clr,[&](int x,int y){return hypot(max({l-x,0.,x-r}),max({b-y,0.,y-t}))<clr;});
 }
 for(auto s:tracks)if(s.net!=net){
  double rr=clr+s.w/2.;
  stamp(m,1<<s.z,s.x*S,s.y*S,s.u*S,s.v*S,rr,[&](int x,int y){return seg(x,y,s.x*S,s.y*S,s.u*S,s.v*S)<rr;});
 }
 for(auto v:vias)if(v.net!=net){
  double rr=clr+RAD;
  stamp(m,15,v.x*S,v.y*S,v.x*S,v.y*S,rr,[&](int x,int y){return hypot(x-v.x*S,y-v.y*S)<rr;});
 }
 return m;
}
int main(){
 ios::sync_with_stdio(false);
 int n,k;cin>>wx>>hy>>n>>k>>L; if(L!=2 && L!=4)return 2;W=wx/S+1;H=hy/S+1;NN=W*H*L;
 for(int i=0;i<n;i++){P p;cin>>p.x>>p.y>>p.w>>p.h>>p.net>>p.mask>>p.escape;pads.push_back(p);}
 vector<int> vw(k),cl(k);vector<vector<int>> pp(k);
 for(int i=0;i<n;i++)if(pads[i].net>=0)pp[pads[i].net].push_back(i);
 for(int i=0;i<k;i++)cin>>vw[i]>>cl[i];
 vector<pair<int,int>> esc(n,{-1,-1});
 for(int i=0;i<n;i++){
  auto p=pads[i]; if(p.net<0||!p.escape||p.mask!=1)continue;
  int w=vw[p.net];
  auto block=obstacles(p.net,w,w/2+GAP+3);
  auto via=obstacles(p.net,w,RAD+GAP+3);
  double best=1e9;
  int bx=-1,by=-1,sx=0,sy=0;
  for(int j=max(0,int(ceil((p.y-p.h/2+2)/S)));j<=min(H-1,int(floor((p.y+p.h/2-2)/S)));j++)
   for(int k=max(0,int(ceil((p.x-p.w/2+2)/S)));k<=min(W-1,int(floor((p.x+p.w/2-2)/S)));k++){
    for(int dx=-1;dx<=1;dx++)for(int dy=-1;dy<=1;dy++)if(dx||dy)
     for(int d=1;d<=30;d++){
      int x=k+d*dx,y=j+d*dy;
      if(min({x*S,y*S,wx-x*S,hy-y*S})<50 || x>=W || y>=H || block[I(x,y,0)])break;
      double clearance=hypot(max(0.,abs(x*S-p.x)-p.w/2),max(0.,abs(y*S-p.y)-p.h/2));
      if(clearance<RAD+9||via[I(x,y,0)]||via[I(x,y,1)])continue;
      double c=hypot(x*S-p.x,y*S-p.y) + (dx&&dy?3:0);
      if(c<best){best=c;bx=x;by=y;sx=k;sy=j;}
     }
   }
  if(bx<0)continue;
  tracks.push_back({p.net,0,w,sx,sy,bx,by});
  vias.push_back({p.net,bx,by});
  esc[i]={bx,by};
 }
 for(int net=0;net<k;net++){
  auto list=pp[net]; if(list.size()<2)continue;
  int width=vw[net],g=width/2+GAP+3.0; auto obs=obstacles(net,width,g);
  auto vis=obstacles(net,width,RAD+GAP+1);
  auto allowed=[&](int z){return z==0||(z==2?cl[net]==2:z==1||cl[net]==0);};
  vector<unsigned char> tree(NN,0);
  auto addpad=[&](int i){
   auto p=pads[i];
   if(esc[i].first>=0)for(int z=0;z<L;z++)if(allowed(z))
    tree[I(esc[i].first,esc[i].second,z)]=1;
   for(int z=0;z<L;z++)if((p.mask&(1<<z))&&allowed(z))
    for(int y=max(0,int(ceil((p.y-p.h/2+2)/S)));y<=min(H-1,int(floor((p.y+p.h/2-2)/S)));y++)
    for(int x=max(0,int(ceil((p.x-p.w/2+2)/S)));x<=min(W-1,int(floor((p.x+p.w/2-2)/S)));x++)
     tree[I(x,y,z)]=1;
  };
  int start=list.front(); addpad(start);list.erase(list.begin());vector<P> done{pads[start]};
  while(!list.empty()){
   auto score=[&](int i){double m=1e9;for(auto p:done)m=min(m,hypot(p.x-pads[i].x,p.y-pads[i].y));return m;};
   auto it=min_element(list.begin(),list.end(),[&](int a,int b){return score(a)<score(b);});auto p=pads[*it];
   vector<int> dist(NN,INF),prev(NN,-1);priority_queue<pair<int,int>,vector<pair<int,int>>,greater<pair<int,int>>> heap;
   int minx=W,maxx=0,miny=H,maxy=0;
   for(int i=0;i<NN;i++)if(tree[i]){int x=i%W,y=(i/W)%H;minx=min(minx,x);maxx=max(maxx,x);miny=min(miny,y);maxy=max(maxy,y);}
   auto heu=[&](int x,int y){int u=max({minx-x,0,x-maxx}),v=max({miny-y,0,y-maxy});return 10*max(u,v)+4*min(u,v);};
   for(int z=0;z<L;z++)if((p.mask&(1<<z))&&allowed(z))
    for(int y=max(0,int(ceil((p.y-p.h/2+2)/S)));y<=min(H-1,int(floor((p.y+p.h/2-2)/S)));y++)
    for(int x=max(0,int(ceil((p.x-p.w/2+2)/S)));x<=min(W-1,int(floor((p.x+p.w/2-2)/S)));x++){
     int i=I(x,y,z);if(!obs[i]){dist[i]=0;heap.push({heu(x,y),i});}
    }
   if(esc[*it].first>=0)for(int z=0;z<L;z++)if(allowed(z)){
    auto [x,y]=esc[*it];
    int i=I(x,y,z);
    if(!obs[i]&&dist[i]){dist[i]=0;heap.push({heu(x,y),i});}
   }
   int end=-1;
   while(!heap.empty()){
    auto [f,i]=heap.top();heap.pop();int x=i%W,y=(i/W)%H,z=i/(W*H);
    if(f!=dist[i]+heu(x,y))continue;if(tree[i]){end=i;break;}
    auto tryit=[&](int u,int v,int t,int cost){
      if(min(u*S,v*S)<26+width/2||wx-u*S<26+width/2||hy-v*S<26+width/2||u>=W||v>=H)return;
      int j=I(u,v,t);int d=dist[i]+cost;
      if(!obs[j]&&dist[j]>d){dist[j]=d;prev[j]=i;heap.push({d+heu(u,v),j});}
    };
    for(int v=-1;v<=1;v++)for(int u=-1;u<=1;u++)if(u||v)
     tryit(x+u,y+v,z,(u&&v?14:10)+(z==0?0:(cl[net]==2&&z==2?0:cl[net]==1?4:1)));
    bool keep=min({x*S,y*S,wx-x*S,hy-y*S})>=50;
    for(int t=0;t<L;t++)if(vis[I(x,y,t)])keep=false;
    if(keep)for(int t=0;t<L;t++)if(t!=z&&allowed(t)){
      bool same=false;for(auto q:vias)if(q.net==net&&q.x==x&&q.y==y){same=true;break;}
      tryit(x,y,t,same?1:cl[net]==1?180:cl[net]==2?40:70);
    }
   }
   if(end<0){cerr<<"unrouted "<<net<<" pad "<<*it<<"\n";list.erase(it);continue;}
   vector<int> path;for(int i=end;i>=0;i=prev[i]){path.push_back(i);tree[i]=1;}
   auto coords=[&](int i){return array<int,3>{i%W,(i/W)%H,i/(W*H)};};
   for(int i=0;i+1<(int)path.size();){
    auto [x,y,z]=coords(path[i]);auto [u,v,t]=coords(path[i+1]);
    if(z!=t){
      if(none_of(vias.begin(),vias.end(),[&](auto q){return q.net==net&&q.x==x&&q.y==y;}))vias.push_back({net,x,y});
      i++;continue;
    }
    int j=i+1,dx=u-x,dy=v-y;
    while(j+1<(int)path.size()){auto [a,b,c]=coords(path[j+1]);if(c!=z||a-u!=dx||b-v!=dy)break;u=a;v=b;j++;}
    tracks.push_back({net,z,width,x,y,u,v});i=j;
   }
   done.push_back(p);addpad(*it);list.erase(it);
  }
 }
 for(auto t:tracks)cout<<"T "<<t.net<<" "<<ID[t.z]<<" "<<t.w<<" "<<t.x*S<<" "<<t.y*S<<" "<<t.u*S<<" "<<t.v*S<<"\n";
 for(auto v:vias)cout<<"V "<<v.net<<" "<<v.x*S<<" "<<v.y*S<<"\n";
}
