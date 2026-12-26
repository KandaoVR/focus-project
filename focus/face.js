// Focus's face. Give it a canvas, feed it /state. No libraries, so it ports to a small screen.
// Every feeling is a handful of numbers. Springs move between them, that is what makes it alive.
const BASE={w:.165,h:.27,r:.42,top:0,slope:0,low:0,gap:.21,x:0,y:0,uneven:0,mouth:0,smile:0,blush:0,glow:1,line:0,cross:0,sweat:0,z:0,q:0,tilt:0}
const FEEL={
 calm:{h:.27,smile:.25},
 listen:{w:.18,h:.32,r:.5,y:-.02,smile:.2},
 happy:{w:.235,h:.25,r:.5,low:.42,blush:.8,smile:.8},
 laugh:{cross:1,blush:1,smile:1},
 curious:{w:.175,h:.28,r:.5,uneven:.32,tilt:.08},
 zoom:{w:.27,h:.34,r:.5,gap:.23,smile:.1},
 guilty:{w:.17,h:.27,top:.18,slope:-.3,sweat:1,smile:-.45,y:.02},
 sly:{w:.2,h:.28,top:.42,slope:.2,smile:.8},
 cross:{w:.2,h:.28,top:.36,slope:.5,smile:-.7},
 shock:{w:.17,h:.4,r:.5,gap:.24,y:-.03,mouth:.5},
 sleepy:{w:.18,h:.26,top:.5,glow:.75},
 off:{line:1,glow:.22,y:.04},
 ask:{w:.185,h:.32,r:.5,uneven:.2,tilt:.09,y:-.02,smile:.15,q:1},
 yawn:{cross:1,y:-.05,mouth:1.5,blush:.4,tilt:.05},
 droop:{w:.18,h:.24,top:.72,glow:.7,y:.03,tilt:-.07},
 asleep:{line:1,z:1,blush:.6,glow:.65,y:.04},
 duty:{w:.17,h:.07,r:.5,glow:.5},
 lost:{h:.27,uneven:-.3,smile:-.3}}
const PLAY={'double-take':'shock','who-me':'guilty',caught:'guilty',busy:'sly',dare:'sly',dance:'laugh',nod:'happy',shake:'cross',sulk:'cross',startle:'shock',curious:'curious',hm:'ask',inspect:'zoom',zoom:'zoom',sigh:'sleepy',peek:'guilty','eye-roll':'cross','coast-clear':'curious'}
export class Face{
 constructor(canvas){this.c=canvas;this.g=canvas.getContext('2d');this.now={...BASE,...FEEL.calm};this.v={};this.goal={...this.now};this.feel='calm'
  this.look=[0,0];this.eye=[0,0];this.blink=0;this.next=1.5;this.t=0;this.dart=[0,0];this.dartAt=0;this.talk=false;this.open=0;this.still=matchMedia('(prefers-reduced-motion: reduce)').matches
  let last=performance.now();const loop=n=>{this.step(Math.min((n-last)/1000,.05));last=n;requestAnimationFrame(loop)};requestAnimationFrame(loop)}
 set(feel){if(feel===this.feel)return;this.feel=feel;this.goal={...BASE,...FEEL[feel]}
  if(!this.blink)this.blink=.001}                      // faces change under a blink
 // Falling asleep and waking are little scenes, timed to the head.
 scene(mode){if(mode!==this.mode){this.mode=mode;this.since=this.t}const t=this.t-this.since
  return mode==='yawn'?(t<2.3?'yawn':t<4.8?'droop':t<5.5?'shock':'droop'):mode==='wakes'?(t<1.4?'droop':t<2.6?'sleepy':'calm'):PLAY[mode]}
 feed(s){
  const said=(s.log?.at(-1)||[0,''])[1],person=s.people?.find(p=>p.age<1)
  const play=this.scene(s.mode)
  this.set(s.mode==='off'?'off':!s.pose?'droop':s.style==='meeting'?'duty':s.mode==='asleep'?'asleep':play||(!s.tracked?'lost':s.speaking?'happy':s.ears==='hearing'?'listen':s.mood==='drowsy'?'sleepy':person?.looking&&s.mood==='naughty'?'sly':'calm'))
  this.talk=!!s.speaking
  const at=s.aim||s.things?.find(t=>t.now)?.at||person?.at   // eyes lead, the head follows
  this.look=at&&s.pose?[at[0]-s.pose[0],at[1]-s.pose[1]].map(v=>Math.max(-1,Math.min(1,v/22))):[0,0]}
 step(dt){
  this.t+=dt;const n=this.now,g=this.goal
  for(const k in g){const v=this.v[k]=((this.v[k]||0)+(g[k]-n[k])*260*dt)*Math.exp(-19*dt);n[k]+=v*dt}
  if(this.blink>0){this.blink+=dt/.17;if(this.blink>=1){this.blink=0;this.next=this.t+(Math.random()<.18?.15:1.6+Math.random()*3.8)}}
  else if(this.t>this.next&&!g.line&&!g.cross)this.blink=.001
  if(this.t>this.dartAt){this.dartAt=this.t+.5+Math.random()*2.2;const wide=this.feel==='guilty'?.8:.16;this.dart=[(Math.random()*2-1)*wide,(Math.random()*2-1)*.12]}
  for(const i of[0,1])this.eye[i]+=(this.look[i]+this.dart[i]-this.eye[i])*Math.min(1,dt*16)
  const want=this.talk?.25+.75*Math.abs(Math.sin(this.t*11)*Math.sin(this.t*6.3+1)):0;this.open+=(want-this.open)*Math.min(1,dt*22)
  this.draw()}
 draw(){
  const c=this.c,d=devicePixelRatio||1,W=c.clientWidth*d|0,H=c.clientHeight*d|0;if(!W||!H)return;if(c.width!==W||c.height!==H){c.width=W;c.height=H}
  const g=this.g,n=this.now,u=Math.min(H*1.32,W*.78),breath=this.still?0:Math.sin(this.t*1.9)*.008
  g.setTransform(1,0,0,1,0,0);g.clearRect(0,0,W,H);g.translate(W/2+this.eye[0]*u*.24,H/2+(this.eye[1]*.13+n.y+breath-.04)*u);g.rotate(n.tilt)
  const ink=`rgba(120,235,255,${n.glow})`;g.fillStyle=g.strokeStyle=ink;g.shadowColor='rgba(60,200,255,.75)';g.shadowBlur=u*.055*n.glow;g.lineCap=g.lineJoin='round'
  const shut=this.blink?Math.abs(1-2*this.blink):1
  for(const side of[-1,1]){
   // The eye on the side it looks to is nearer, so it is a little larger.
   const near=1+side*(this.eye[0]*.13+n.uneven*.5),w=n.w*u*near,h=Math.max(n.h*u*near*shut,u*.022)*(1-Math.min(1,Math.max(n.line,n.cross)))
   g.save();g.translate(side*n.gap*u,0)
   if(h>u*.02){
    // Lids are cut out of the clip, so the glow stays outside.
    const a=n.top*h,b=n.slope*h*-side;g.beginPath();g.moveTo(-u,-h/2+a-b*2);g.lineTo(u,-h/2+a+b*2);g.lineTo(u,u);g.lineTo(-u,u);g.closePath();if(n.top>.03)g.clip()
    g.beginPath()
    if(n.low>.05){                                      // smiling eyes: a dome with the cheek pushing up
     g.moveTo(-w/2,h*.28);g.bezierCurveTo(-w/2,-h*.66,w/2,-h*.66,w/2,h*.28);g.quadraticCurveTo(0,h*(.28-n.low*.75),-w/2,h*.28)}
    else g.roundRect(-w/2,-h/2,w,h,Math.min(w,h)*n.r)
    g.fill()}
   if(n.line>.1){g.globalAlpha=Math.min(1,n.line);g.lineWidth=u*.04;g.beginPath();g.arc(0,-u*.05,u*.095,.18*Math.PI,.82*Math.PI);g.stroke()}
   if(n.cross>.1){const q=u*.085*Math.min(1,n.cross);g.lineWidth=u*.042;g.beginPath();g.moveTo(side*q,-q);g.lineTo(-side*q*.8,0);g.lineTo(side*q,q);g.stroke()}
   g.restore()
   if(n.blush>.05){g.save();g.shadowColor='rgba(255,90,120,.7)';g.strokeStyle=`rgba(255,105,130,${Math.min(1,n.blush)*.9})`;g.lineWidth=u*.02;for(const i of[-1,0,1]){const x=side*(n.gap+.07)*u+i*u*.042;g.beginPath();g.moveTo(x+u*.013,u*.215);g.lineTo(x-u*.013,u*.255);g.stroke()}g.restore()}}
  const open=Math.max(this.open,n.mouth),m=u*.07,y=u*.25
  if(open>.08){g.beginPath();g.ellipse(0,y,m*(.75-.2*open),m*(.2+open*.62),0,0,7);g.fill()}
  else if(Math.abs(n.smile)>.12&&n.line<.5){g.lineWidth=u*.026;g.beginPath();g.moveTo(-m,y-n.smile*m*.25);g.quadraticCurveTo(0,y+n.smile*m*.85,m,y-n.smile*m*.25);g.stroke()}
  if(n.sweat>.2){const f=this.t*.55%1,x=(n.gap+n.w)*u*1.02,s=u*.032;g.globalAlpha=Math.min(1,n.sweat)*(1-f);g.beginPath();g.moveTo(x,-u*.27+f*u*.16-s*1.7);g.quadraticCurveTo(x+s*1.5,-u*.27+f*u*.16+s,x,-u*.27+f*u*.16+s);g.quadraticCurveTo(x-s*1.5,-u*.27+f*u*.16+s,x,-u*.27+f*u*.16-s*1.7);g.fill();g.globalAlpha=1}
  if(n.q>.3){g.globalAlpha=Math.min(1,n.q);g.font=`700 ${u*.17}px "Avenir Next",system-ui,sans-serif`;g.fillText('?',u*.36,u*(-.14+.012*Math.sin(this.t*5)));g.globalAlpha=1}
  if(n.z>.3)for(const i of[0,1,2]){const f=(this.t*.28+i/3)%1;g.globalAlpha=Math.sin(f*Math.PI)*n.z*.9;g.font=`700 ${u*(.06+.07*f)}px "Avenir Next",system-ui,sans-serif`;g.fillText('z',u*(.3+.13*f+.025*Math.sin(f*9)),u*(-.12-.26*f));g.globalAlpha=1}
 }}
