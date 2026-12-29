const {createCanvas,GlobalFonts,loadImage,Path2D}=require('@napi-rs/canvas'),fs=require('fs'),{spawn}=require('child_process'),{once}=require('events');
for(let w of [400,500,600,700])GlobalFonts.registerFromPath('node_modules/@fontsource/inter/files/inter-latin-'+w+'-normal.woff2','Face'+w);
const W=1920,H=1080, screen=createCanvas(W,H),c=screen.getContext('2d'),ink='#181b1b',gray='#62666a',white='#ffffff',green='#cefa79',pi=Math.PI;
let t,mascot;
const clamp=x=>Math.max(0,Math.min(1,x)),mix=(a,b,u)=>a+(b-a)*u,phase=(a,b)=>clamp((t-a)/(b-a)),ease=u=>u*u*u*(10+u*(-15+6*u)),E=(a,b)=>ease(phase(a,b)),show=(a,b,d,e)=>E(a,b)*(1-E(d,e));
function layer(alpha,x,y,z,fn,r=0){if(alpha<.001||z<.001)return;c.save();c.globalAlpha*=alpha;c.translate(x,y);c.rotate(r);c.scale(z,z);fn();c.restore()}
function box(x,y,w,h,r,color,edge){if(w<=0)return;c.beginPath();c.roundRect(x,y,w,h,r);c.fillStyle=color;c.fill();if(edge){c.strokeStyle=edge;c.lineWidth=1.5;c.stroke()}}
function circle(x,y,r,color){c.fillStyle=color;c.beginPath();c.arc(x,y,r,0,pi*2);c.fill()}
function path(d,col,width=0){let p=new Path2D(d);if(width){c.strokeStyle=col;c.lineWidth=width;c.lineCap='round';c.lineJoin='round';c.stroke(p)}else{c.fillStyle=col;c.fill(p)}}
function shadow(blur,y,color,fn){c.save();c.shadowColor=color;c.shadowBlur=blur;c.shadowOffsetY=y;fn();c.restore()}
function font(s,w){c.font=s+'px Face'+w;c.letterSpacing=(-s*.038)+'px'}
function txt(str,x,y,s,w=500,col=ink,a='center'){font(s,w);c.fillStyle=col;c.textAlign=a;c.textBaseline='middle';c.fillText(str,x,y);return c.measureText(str).width}
function glow(x,y,w,h,col){layer(1,x,y,1,()=>{c.scale(w,h);let g=c.createRadialGradient(0,0,0,0,0,1);g.addColorStop(0,col);g.addColorStop(1,col.slice(0,7)+'00');circle(0,0,1,g)})}
const types=['PDF','DOC','CSV'],name=['Guia de viagens','Reembolsos','Prazos'],colors=[['#ff9279','#ea443b'],['#78b7ff','#3562ef'],['#57d6af','#039875']];
function doc(i,x,y,z,r=0){layer(1,x,y,z,()=>{
 let g=c.createLinearGradient(-55,-75,45,72);g.addColorStop(0,colors[i][0]);g.addColorStop(1,colors[i][1]);
 shadow(22*z,13*z,colors[i][1]+'40',()=>path('M-41 -76H16L60 -32V56Q60 76 40 76H-41Q-60 76 -60 56V-57Q-60 -76 -41 -76',g));
 shadow(8,5,'#00000022',()=>path('M16 -76L60 -32H33Q16 -32 16 -49Z','#ffffffa8'));
 path(['M-43 -17 Q-27 -55 -27 -21 T-10 -23 L2 -23 M-42 -9H2','M-41 -39H-14 M-41 -26H2 M-41 -13H-7','M-40 -41H-2V-10H-40Z M-40 -30H-2 M-40 -20H-2 M-27 -41V-10'][i],white,4);
 shadow(13*z,6*z,'#0000001b',()=>box(-74,14,92,46,23,'#fffffff7'));txt(types[i],-28,37,23,700);
},r)}
function frog(x,y,s){c.drawImage(mascot,x-s/2,y-s/2,s,s)}
function cursor(x,y,z){layer(1,x,y,z,()=>{let d='M0 0L4 47L16 35L26 55L35 50L25 31L43 30Z';shadow(7,4,'#0003',()=>path(d,white,6));path(d,ink)})}
function heading(str,y,start){let u=E(start,start+.72);layer(u,960,y+42*(1-u),1,()=>txt(str,0,0,66,600))}
function paint(){
 box(0,0,W,H,0,'#fcfcfa');
 const halo=1-show(1.9,3,7.4,9)+.05;
 layer(Math.min(1,halo),0,0,1,()=>{glow(660+150*Math.sin(t*.51),780,950,530,'#d0eda34a');glow(1330,680+120*Math.cos(t),720,610,'#c1dfff48');glow(1130,940,850,390,'#ffe2b440')});
 let end=t>21.5;
 if(t<2.9||end){
 let a=end?E(21.85,22.64):1-E(2.02,2.72),u=end?E(21.85,22.8):E(-.2,.72);
 layer(a,960,518+60*(1-u)-74*(1-a),.94+.06*u+.07*(1-a),()=>{
 for(let i=0;i<3;i++){let q=phase((end?21.7:-.3)+i*.24,(end?24.4:2.5)+i*.24);layer(Math.sin(q*pi)*.36,0,-91,1,()=>{c.beginPath();c.ellipse(0,0,100+540*q,24+125*q,0,0,2*pi);c.lineWidth=2;c.strokeStyle='#8eaa79';c.stroke()})}
 frog(0,-187+40*(1-u),310);
 let v=E(end?22:0,end?22.85:.75);layer(v,0,70+50*(1-v),1,()=>txt('Lilypad',0,0,146,600));
 let b=E(end?22.32:.39,end?23.12:1.1);layer(b,0,208+32*(1-b),1,()=>txt(end?'Veja de onde vem cada resposta.':'Converse com seus arquivos.',0,0,46,400,'#464c49'));
 });}
 if(t>2&&t<8.6){
 let a=show(2.15,2.92,7.68,8.42),focus=E(3.25,4.38),pan=E(6.42,7.51),push=E(7.76,8.5),tap=show(7.44,7.6,7.6,7.79),z=1+focus*.89+pan*.98-push*1.38;
 layer(a,960+focus*480-pan*1630,540+110*(1-a)-push*335,z,()=>{
 c.translate(0,-168*focus-61*pan);
 layer(1-focus,0,0,1,()=>{frog(0,-250,151);txt('O que vamos descobrir?',0,-105,65,500)});
 shadow(37,17,'#2025311f',()=>box(-570,63,1140,238,45,'#eeeef0','#c9c9cc'));
 shadow(8,3,'#17191c12',()=>box(-559,74,1118,216,36,white,'#dedee1'));
 let q='Como peço reembolso de viagem?',n=Math.floor(q.length*phase(4.04,6.23)),str=q.slice(0,n);
 let len=txt(n?str:'Pergunte alguma coisa...',-521,134,37,400,n?ink:'#909298','left');
 if(t>3.83&&t<7.47&&(n<q.length||Math.cos(t*8)>0))box(-521+(n?len:0),112,3,45,1,'#4484ff');
 path('M-514 240h24 M-502 228v24 M-444 228h13l7 7v17h-20Z M-431 228v7h7 M-439 241h10 M-439 246h8 M-307 238l6 6 6 -6',ink,2.3);txt('Fontes',-367,240,25);
 txt('gpt-6-luna',366,240,24);path('M440 237l5 5 5 -5',ink,2);
 layer(1,503,240,1-tap*.16,()=>{box(-34,-34,68,68,21,tap>.6?green:'#202120');path('M0 13V-13 M-12 -1L0 -13L12 -1',tap>.6?ink:white,3)});
 let v=E(2.85,3.94),w=E(6.29,7.49);
 layer(show(2.84,3.19,3.96,4.24)+show(6.26,6.68,7.7,8),0,0,1,()=>cursor(mix(10,-489,v)+w*998,mix(390,140,v)+w*105+Math.sin(pi*w)*113,(1-.16*tap)*1.15/z));
 },.012*Math.sin(focus*pi)-.018*Math.sin(pan*pi))}
 // A single set of documents travels from the search results into the Atlas.
 if(t>7.86&&t<17.85){
 let atlas=E(11.35,12.78),out=E(16.82,17.72),a=1-out;
 layer(show(7.92,8.71,11.12,11.98),960,290-110*atlas,1,()=>{frog(0,-27,244);txt('Buscando nas fontes',-10,162,57,500);for(let j=0;j<3;j++)circle(277+j*18,176-9*Math.sin(t*6-j),5,gray)});
 layer(show(11.65,12.5,16.75,17.43),0,0,1,()=>{heading('O Atlas conecta seus arquivos.',171,11.65);txt('As linhas mostram quais documentos citam outros.',960,265,35,400,gray)});
 let pos=[0,1,2].map(i=>[960+(i-1)*mix(374,555,atlas),mix(688,615+[56,-100,84][i],atlas)+9*Math.sin(2*t+i)]);
 layer(atlas*a,0,0,1,()=>{
 for(let i=0;i<3;i++){let [x,y]=pos[i];glow(x,y,327,228,colors[i][0]+'62');glow(x,y,220,132,['#ffcc8966','#9ca6ff55','#c3fb7e88'][i])}
 for(let j=0;j<2;j++){
 let [x,y]=pos[j],[X,Y]=pos[j+1],p=phase(12.32+j*1.36,13.93+j*1.36);
 let point=u=>[mix(x,X,u),mix(y,Y,u)-Math.sin(pi*u)*(j?69:133)];
 c.beginPath();c.moveTo(x,y);for(let k=1;k<=110;k++)c.lineTo(...point(k/110*p));c.lineWidth=3;c.strokeStyle='#506052';c.setLineDash([7,12]);c.lineDashOffset=-t*19;c.stroke();c.setLineDash([]);
 let b=point(p);circle(...b,14,white);circle(...b,9,ink);
 }
 });
 pos.forEach(([x,y],i)=>{let u=E(8.47+i*.49,9.39+i*.49),hit=show(9.28+.49*i,9.66+.49*i,11.3,11.78);
 layer(u*a,mix(x,960,out),y+120*(1-u)-130*out,(.68+.32*u)*(1-.53*out),()=>{
 doc(i,0,0,1.15+.12*atlas+.055*Math.sin(u*pi),(i-1)*(.095+.15*(1-u))+.033*Math.sin(t*2+i));
 txt(name[i],0,151,35,500);
 layer(hit,56,-70,1,()=>{circle(0,0,25,white);circle(0,0,21,green);path('M-10 0l7 7 13 -15',ink,3.5)});
 let k=E(12.52+i*1.32,13.16+i*1.32);
 layer(k,0,221+20*(1-k),1,()=>{let text=['Guarde os recibos','Envie pelo portal','5 dias úteis após a viagem'][i];font(30,500);let w=c.measureText(text).width+54;box(-w/2,-30,w,60,30,'#ffffffdc');txt(text,0,0,30,500)});
 })})
 }
 if(t>17&&t<22.4){
 let a=show(17.04,17.91,21.59,22.35),u=E(17.05,18.04);
 layer(a,960,540+100*(1-u)-85*E(21.6,22.35),.94+.06*u+.04*phase(18,22),()=>{
 frog(0,-319,255);
 txt('Como peço reembolso de viagem?',0,-124,40,500,gray);
 let lines=['Envie os recibos pelo portal','em até 5 dias úteis após a viagem.'];
 lines.forEach((line,i)=>{let b=E(17.66+i*.32,18.37+i*.32);layer(b,0,5+i*92+32*(1-b),1,()=>{
 if(i){font(71,600);let x=-c.measureText(line).width/2+c.measureText('em até ').width;box(x-4,-35,359*E(18.7,19.56),78,15,'#d6f999')}
 txt(line,0,0,71,600)})});
 name.forEach((s,i)=>{let v=E(18.78+i*.19,19.39+i*.19);layer(v,(i-1)*338,272+45*(1-v),1,()=>{shadow(14,6,'#1724110c',()=>box(-160,-49,320,98,49,white,'#e4e6e4'));doc(i,-107,0,.39);txt(s,24,0,27,500)})})
 })}
}
async function run(){
 let preview=process.argv.includes('--preview'),fps=60,ff;
 if(!preview)ff=spawn('node_modules/@ffmpeg-installer/win32-x64/ffmpeg.exe',['-loglevel','error','-y','-f','rawvideo','-pix_fmt','rgba','-s','1920x1080','-r','60','-i','-','-i',fs.readdirSync('.').find(s=>s.startsWith('music-')&&s.endsWith('.wav')),'-af','atempo=0.89,afade=t=out:st=24:d=1','-t','25','-c:a','aac','-b:a','192k','-vcodec','libx264','-preset','veryfast','-crf','15','-pix_fmt','yuv420p','-movflags','+faststart','Lilypad.mp4'],{stdio:['pipe','inherit','inherit']});
 let sheet=createCanvas(1440,1350),g=sheet.getContext('2d'),j=0,last=-1;
 for(let i of preview?[1.7,3.1,5.9,6.32,7.51,9.5,11,12.9,14.47,16.55,17.95,19.8,21.5,22.75,24].map(x=>Math.round(x*fps)):Array.from({length:25*fps},(_,i)=>i)){
 t=i/fps;let frame=Math.floor(t<2.8?t*30:t<8?84+(t-2.8)*11:t<17?145+Math.min(128,(t-8)*30):t<22.22?274+Math.max(0,t-17.54)*30:Math.min(484,421+(t-22.22)*22));
 if(frame!==last){mascot=await loadImage('frames/'+frame+'.png');last=frame}
 paint();
 if(preview){g.drawImage(screen,j%3*480,Math.floor(j/3)*270,480,270);j++}
 else {if(!ff.stdin.write(screen.data()))await once(ff.stdin,'drain');if(i%120===0)console.log(t)}
 }
 if(preview)fs.writeFileSync('preview.jpg',sheet.toBuffer('image/jpeg',94));else{ff.stdin.end();process.exitCode=await once(ff,'close').then(([code])=>code)}
}
run()
