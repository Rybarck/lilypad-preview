"use strict";
// Bounded interactive simulation over the already-authorized local visual snapshot.
window.GraphPhysicsController = class GraphPhysicsController {
  constructor(renderer) {
    this.renderer = renderer; this.nodes = []; this.edges = []; this.selected = new Set(); this.pinned = new Set();
    this.settings = {repulsion: 900, attraction: .008, distance: 90, gravity: .0008, damping: .82, collision: 20, community: .0008, speed: 1};
    this.alpha = 0; this.frame = 0; this.paused = false; this.drag = null; this.layoutMode = "organic"; this.phase = 0; this.lastTick = 0;
    renderer.setDragHandler((...args) => this.interact(...args));
    if (typeof document !== "undefined") document.addEventListener("visibilitychange", () => { if (!document.hidden && !document.getElementById("atlas-view")?.hidden) this.reheat(); });
  }
  setGraph(graph) {
    cancelAnimationFrame(this.frame); this.frame = 0; this.drag = null; this.selected.clear();
    this.nodes = graph.nodes; const byId = new Map(this.nodes.map(n => [n.id, n]));
    this.pinned = new Set([...this.pinned].filter(id => byId.has(id)));
    this.edges = graph.edges.map(e => [byId.get(e.source), byId.get(e.target),
      Number.isFinite(e.weight) ? Math.max(.1, Math.min(2, e.weight)) : 1]).filter(e => e[0] && e[1]);
    this.nodes.forEach(n => { n.vx = 0; n.vy = 0; n.initialX = n.x; n.initialY = n.y; });
    this.syncSelection(); this.reheat();
  }
  syncSelection() { this.renderer.setInteractionSets(this.selected, this.pinned); }
  reheat() { this.alpha = 1; if (!this.paused && !this.frame && this.nodes.length && this.nodes.length <= 1000) this.frame = requestAnimationFrame(time => this.tick(time)); }
  configure(key, value) { this.settings[key] = value; this.reheat(); }
  setLayoutMode(mode) { this.layoutMode = mode === "constellation" ? "constellation" : "organic"; }
  interact(action, id, x, y, event) {
    const node = this.nodes.find(n => n.id === id); if (!node) return;
    if (action === 'select') { if (!event.shift) this.selected.clear(); if (event.shift && this.selected.has(id)) this.selected.delete(id); else this.selected.add(id); this.syncSelection(); return; }
    if (action === 'move') {
      if (!this.drag) {
        let members = event.alt ? this.nodes.filter(n => n.component === node.component) : this.selected.has(id) ? this.nodes.filter(n => this.selected.has(n.id)) : [node];
        this.drag = {node, members, offsets: members.map(n => [n.x - node.x, n.y - node.y]), pointerX: x, pointerY: y, originX: node.x, originY: node.y};
      }
      const d = this.drag, nx = d.originX + x - d.pointerX, ny = d.originY + y - d.pointerY;
      d.members.forEach((n, i) => { n.x = nx + d.offsets[i][0]; n.y = ny + d.offsets[i][1]; n.vx = n.vy = 0; });
      this.renderer.refreshPositions(); this.reheat();
    } else if (action === 'end') { this.drag = null; this.reheat(); }
  }
  togglePin() { for (const id of this.selected) this.pinned.has(id) ? this.pinned.delete(id) : this.pinned.add(id); this.syncSelection(); this.reheat(); return this.pinned.size; }
  reset() { this.nodes.forEach(n => { n.x=n.initialX; n.y=n.initialY; n.vx=n.vy=0; }); this.pinned.clear(); this.syncSelection(); this.renderer.refreshPositions(); this.reheat(); }
  togglePause() { this.paused = !this.paused; if (!this.paused) this.reheat(); return this.paused; }
  setPaused(value) { this.paused = Boolean(value); if (!this.paused) this.reheat(); return this.paused; }
  repulsion(nodes, fx, fy, strength) {
    if (!nodes.length || strength === 0) return;
    let minX = Infinity, minY = Infinity, maxX = -Infinity, maxY = -Infinity;
    for (const n of nodes) { minX=Math.min(minX,n.x); minY=Math.min(minY,n.y); maxX=Math.max(maxX,n.x); maxY=Math.max(maxY,n.y); }
    const size=Math.max(1,maxX-minX,maxY-minY)+.01;
    const build=(ids,x,y,width,depth)=>{
      let sx=0,sy=0; for(const i of ids){sx+=nodes[i].x;sy+=nodes[i].y;}
      const cell={x,y,width,mass:ids.length,cx:sx/ids.length,cy:sy/ids.length,ids:null,children:null};
      if(ids.length<=1 || depth>=16){cell.ids=ids;return cell;}
      const half=width/2,buckets=[[],[],[],[]];
      for(const i of ids){const n=nodes[i],q=(n.x>=x+half?1:0)+(n.y>=y+half?2:0);buckets[q].push(i);}
      cell.children=[];
      buckets.forEach((bucket,q)=>{if(bucket.length)cell.children.push(build(bucket,x+(q%2)*half,y+(q>=2?half:0),half,depth+1));});
      return cell;
    };
    const root=build(nodes.map((_,i)=>i),minX,minY,size,0);
    const apply=(i,dx,dy,mass,otherIndex=-1)=>{
      let d=Math.hypot(dx,dy);
      if(d<.01){const sign=otherIndex>=0 ? (i<otherIndex?-1:1) : (i%2?1:-1);dx=sign*.01;dy=sign*.01;d=Math.hypot(dx,dy);}
      const amount=strength*mass/(d*d*d); fx[i]+=dx*amount; fy[i]+=dy*amount;
    };
    for(let i=0;i<nodes.length;i++){
      const node=nodes[i], stack=[root];
      while(stack.length){const cell=stack.pop();
        if(cell.ids){for(const j of cell.ids)if(j!==i)apply(i,node.x-nodes[j].x,node.y-nodes[j].y,1,j);continue;}
        const dx=node.x-cell.cx,dy=node.y-cell.cy,d=Math.hypot(dx,dy);
        const contains=node.x>=cell.x && node.x<=cell.x+cell.width && node.y>=cell.y && node.y<=cell.y+cell.width;
        if(!contains && d>0 && cell.width/d<.7)apply(i,dx,dy,cell.mass); else stack.push(...cell.children);
      }
    }
  }
  collisions(nodes, fx, fy, radius) {
    if(radius<=0)return;
    const grid=new Map();
    nodes.forEach((n,i)=>{const key=`${Math.floor(n.x/radius)},${Math.floor(n.y/radius)}`; if(!grid.has(key))grid.set(key,[]);grid.get(key).push(i);});
    for(let i=0;i<nodes.length;i++){
      const a=nodes[i],x=Math.floor(a.x/radius),y=Math.floor(a.y/radius);
      for(let oy=-1;oy<=1;oy++)for(let ox=-1;ox<=1;ox++)for(const j of grid.get(`${x+ox},${y+oy}`)||[]){
        if(j<=i)continue; let dx=a.x-nodes[j].x,dy=a.y-nodes[j].y,d=Math.hypot(dx,dy);
        if(d>=radius)continue;
        if(d<.01){dx=(i%2?1:-1)*.01;dy=.01;d=Math.hypot(dx,dy);}
        const force=(radius-d)*.12/d,xForce=dx*force,yForce=dy*force;
        fx[i]+=xForce;fy[i]+=yForce;fx[j]-=xForce;fy[j]-=yForce;
      }
    }
  }
  tick(time) {
    this.frame = 0; if (this.paused) return;
    if (typeof document !== "undefined" && (document.hidden || document.getElementById("atlas-view")?.hidden)) return;
    const ambient = this.layoutMode === "constellation" && this.nodes.length > 0 && !window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
    if (ambient && Number.isFinite(time) && time - this.lastTick < 32) { this.frame=requestAnimationFrame(next => this.tick(next)); return; }
    if (Number.isFinite(time)) this.lastTick=time;
    if (ambient) this.phase += .025;
    const s=this.settings, nodes=this.nodes, fx=new Float64Array(nodes.length), fy=new Float64Array(nodes.length), index=new Map(nodes.map((n,i)=>[n,i]));
    this.repulsion(nodes, fx, fy, s.repulsion);
    this.collisions(nodes, fx, fy, s.collision);
    for(const [a,b,weight] of this.edges) { const i=index.get(a), j=index.get(b), dx=b.x-a.x, dy=b.y-a.y, d=Math.max(1,Math.hypot(dx,dy)), layoutWeight=this.layoutMode === "constellation" ? (a.component === b.component ? .75 : .45) : 1, f=(d-s.distance)*s.attraction*weight*layoutWeight; fx[i]+=dx/d*f; fy[i]+=dy/d*f; fx[j]-=dx/d*f; fy[j]-=dy/d*f; }
    const centers=new Map(); for(const n of nodes) { const c=centers.get(n.component)||[0,0,0]; c[0]+=n.x;c[1]+=n.y;c[2]++;centers.set(n.component,c); }
    const dragged=new Set(this.drag?.members || []); let energy=0;
    nodes.forEach((n,i)=>{ if(this.pinned.has(n.id)||dragged.has(n)) return; const c=centers.get(n.component), communityScale=this.layoutMode === "constellation" ? 4 : 1; fx[i]+=-n.x*s.gravity+(c[0]/c[2]-n.x)*s.community*communityScale; fy[i]+=-n.y*s.gravity+(c[1]/c[2]-n.y)*s.community*communityScale; if(ambient) { fx[i]+=.12*Math.sin(this.phase+i*1.71); fy[i]+=.12*Math.cos(this.phase*.83+i*1.71); } n.vx=Math.max(-12,Math.min(12,(n.vx+fx[i]*this.alpha)*s.damping)); n.vy=Math.max(-12,Math.min(12,(n.vy+fy[i]*this.alpha)*s.damping)); n.x+=n.vx*s.speed; n.y+=n.vy*s.speed; energy+=n.vx*n.vx+n.vy*n.vy; });
    this.renderer.refreshPositions(); this.alpha=ambient ? Math.max(.3,this.alpha*.985) : this.alpha*.985;
    if(ambient || this.drag || (this.alpha>.015 && (energy/Math.max(1,nodes.length)>.0001 || this.alpha>.1))) this.frame=requestAnimationFrame(next => this.tick(next));
  }
};
