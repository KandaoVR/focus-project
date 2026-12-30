export function bindGimbal(pad, knob, act) {
  let pointer=null, dragging=false, command='stop', pending=Promise.resolve()
  let holdTimer, tapDirection=null
  const arrowCommand = dir => dir + (['left','right'].includes(dir) ? ':20' : ':10')
  function sendGimbal(next){
   pending=pending.then(()=>act('gimbal',next)).catch(()=>{})
  }
  function drive(next){
   if(next===command)return
   command=next
   sendGimbal(next)
  }
  function releasePad(){
   clearTimeout(holdTimer)
   tapDirection=null
   pointer=null
   dragging=false
   knob.style.transform=''
   drive('stop')
  }
  pad.onpointerdown=e=>{
   if(pointer!==null||e.button!==0||!(e.target===knob||e.target.dataset.dir))return
   pointer=e.pointerId
   pad.setPointerCapture(pointer)
   dragging=e.target===knob
   if(!dragging){
     tapDirection=e.target.dataset.dir
     holdTimer=setTimeout(()=>{drive(arrowCommand(tapDirection));tapDirection=null},180)
   }
  }
  pad.onpointermove=e=>{
   if(!dragging||pointer!==e.pointerId)return
   const rect=pad.getBoundingClientRect()
   const x=e.clientX-rect.left-rect.width/2,y=e.clientY-rect.top-rect.height/2
   const distance=Math.hypot(x,y), scale=Math.min(1,28/(distance||1))
   knob.style.transform='translate('+x*scale+'px,'+y*scale+'px)'
   const dir=Math.abs(x)>Math.abs(y)?(x<0?'left':'right'):(y<0?'up':'down')
   drive(distance<8?'stop':dir+':60')
  }
  pad.onpointerup=e=>{
   if(pointer!==e.pointerId)return
   if(tapDirection)sendGimbal(tapDirection+':step')
   releasePad()
  }
  pad.onpointercancel=pad.onlostpointercapture=e=>{if(pointer===e.pointerId)releasePad()}
  pad.onkeydown=e=>{
   if(e.target.dataset.dir&&[' ','Enter'].includes(e.key)){e.preventDefault();drive(arrowCommand(e.target.dataset.dir))}
  }
  pad.onkeyup=e=>{if([' ','Enter'].includes(e.key))releasePad()}
  pad.onfocusout=()=>{if(pointer===null)releasePad()}
  window.addEventListener('pagehide',releasePad)
  window.addEventListener('blur',releasePad)
  document.addEventListener('visibilitychange',()=>{if(document.hidden)releasePad()})
  return {releasePad, flushed: () => pending}
}
