const fs=require('fs'),{chromium}=require('playwright-core');
(async()=>{
 const b=await chromium.launch({channel:'chrome',args:['--enable-unsafe-swiftshader','--use-angle=swiftshader']});
 try{
 const p=await b.newPage();
 await p.setContent('<canvas style="width:420px;height:420px"></canvas>');
 await p.evaluate(()=>{window.IntersectionObserver=undefined;window.requestAnimationFrame=f=>{window.next=f;return 1};performance.now=()=>window.time;window.time=0;let k=7;Math.random=()=>((k=k*16807%2147483647)/2147483647)});
 await p.addScriptTag({path:'../src/nexus/studio/frog.js'});
 await p.evaluate(()=>{window.c=document.querySelector('canvas');window.f=NexusFrog.mountFrog(c,{state:'idle',animate:true,followPointer:false});if(!f)throw Error('WebGL')});
 fs.mkdirSync('frames',{recursive:true});
 for(let i=0;i<485;i++){
 let data=await p.evaluate(n=>{window.time=(n+1)*1000/30;if(n===145)f.update({state:'thinking'});if(n===274)f.update({state:'done'});next(time);return c.toDataURL().split(',')[1]},i);
 fs.writeFileSync('frames/'+i+'.png',Buffer.from(data,'base64'));
 }
 }finally{await b.close()}
})();
