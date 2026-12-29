"use strict";
// Synthetic CPU-only timing; rendering, worker layout and browser scheduling are excluded.
const fs = require("fs"), vm = require("vm"), {performance} = require("perf_hooks");
const context = {window:{},requestAnimationFrame:()=>1,cancelAnimationFrame:()=>{},Float64Array,Map,Set,Math};
vm.createContext(context); vm.runInContext(fs.readFileSync("src/nexus/studio/atlas-physics.js","utf8"),context);
for(const count of [100,500,1000]) {
  const renderer={setDragHandler:()=>{},setInteractionSets:()=>{},refreshPositions:()=>{}};
  const physics=new context.window.GraphPhysicsController(renderer);
  const nodes=Array.from({length:count},(_,i)=>({id:String(i),x:(i%40)*30,y:Math.floor(i/40)*30,component:0}));
  const edges=nodes.slice(1).map((n,i)=>({source:nodes[i].id,target:n.id}));
  physics.setGraph({nodes,edges}); physics.tick();
  const samples=[];
  for(let i=0;i<10;i++){physics.alpha=1;const start=performance.now();physics.tick();samples.push(performance.now()-start);}
  console.log(JSON.stringify({synthetic:true,nodes:count,edges:edges.length,frames:samples.length,mean_ms:samples.reduce((a,b)=>a+b,0)/samples.length,max_ms:Math.max(...samples)}));
}
