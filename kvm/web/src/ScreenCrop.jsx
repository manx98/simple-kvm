import {useEffect,useRef,useState} from 'react'

export const FULL=[0,0,1,1]
const min=.02
const clamp=(v,l=0,r=1)=>Math.max(l,Math.min(r,v))
export const valid=r=>Array.isArray(r)&&r.length===4&&r.every(v=>Number.isFinite(v)&&v>=0&&v<=1)&&r[2]-r[0]>=min&&r[3]-r[1]>=min
function point(e){
 const r=e.currentTarget.getBoundingClientRect()
 return [clamp((e.clientX-r.left)/r.width),clamp((e.clientY-r.top)/r.height)]
}
const pct=n=>100*n+'%'
const handles=['n','s','w','e','nw','ne','sw','se']
const handleLabels=['上边','下边','左边','右边','左上角','右上角','左下角','右下角']
function adjust([l,t,r,b],dx,dy,m){
 if(m==='move'){
  const x=clamp(dx,-l,1-r),y=clamp(dy,-t,1-b)
  return [l+x,t+y,r+x,b+y]
 }
 return [m.includes('w')?clamp(l+dx,0,r-min):l,m.includes('n')?clamp(t+dy,0,b-min):t,
  m.includes('e')?clamp(r+dx,l+min,1):r,m.includes('s')?clamp(b+dy,t+min,1):b]
}
export function ScreenCrop({value,onChange,source,apply}){
 const drag=useRef(null),box=useRef(null),lens=useRef(null)
 const [active,select]=useState('se')
 const [l,t,r,b]=value
 useEffect(()=>{box.current?.focus({preventScroll:true})},[])
 useEffect(()=>{
  const draw=()=>{
   const img=source.current,cv=lens.current
   if(!img||!cv||!img.width||!img.height)return
   const x=active.includes('w')?l:active.includes('e')?r:(l+r)/2
   const y=active.includes('n')?t:active.includes('s')?b:(t+b)/2
   const ctx=cv.getContext('2d')
   ctx.fillStyle='#060a06';ctx.fillRect(0,0,128,128)
   ctx.imageSmoothingEnabled=false
   ctx.drawImage(img,Math.round(x*img.width)-16,Math.round(y*img.height)-16,32,32,0,0,128,128)
   ctx.fillStyle='#48f3a0';ctx.fillRect(48,64,32,1);ctx.fillRect(64,48,1,32)
  }
  draw()
  const timer=setInterval(draw,60)
  return ()=>clearInterval(timer)
 },[source,active,l,t,r,b])
 function down(e){
  if(e.button!==0||drag.current)return
  e.preventDefault()
  box.current.focus({preventScroll:true})
  const m=e.target.dataset.mode||''
  if(handles.includes(m))select(m)
  else if(m!=='move'||value.every((v,i)=>v===FULL[i]))select('se')
  drag.current={id:e.pointerId,from:point(e),value,mode:m==='move'&&value.every((v,i)=>v===FULL[i])?'':m}
  e.currentTarget.setPointerCapture(e.pointerId)
 }
 function move(e){
  const d=drag.current
  if(d?.id!==e.pointerId)return
  const [x,y]=point(e),[a,b]=d.from
  onChange(d.mode?adjust(d.value,x-a,y-b,d.mode):[Math.min(x,a),Math.min(y,b),Math.max(x,a),Math.max(y,b)])
 }
 function end(e){if(drag.current?.id===e.pointerId)drag.current=null}
 function key(e){
  if(e.key==='Enter'){e.preventDefault();apply();return}
  if(!e.key.startsWith('Arrow')||!valid(value))return
  const c=source.current,k=e.shiftKey?10:1
  if(!c?.width||!c.height)return
  e.preventDefault()
  const dx=(Number(e.key==='ArrowRight')-Number(e.key==='ArrowLeft'))*k/c.width
  const dy=(Number(e.key==='ArrowDown')-Number(e.key==='ArrowUp'))*k/c.height
  onChange(adjust(value,dx,dy,active))
 }
 return <div ref={box} className="calibration-overlay" tabIndex={0} aria-label="屏幕区域框选"
  onKeyDown={key} onPointerDown={down} onPointerMove={move} onPointerUp={end} onLostPointerCapture={end}>
  <div className="calibration-selection" data-mode="move" style={{left:pct(l),top:pct(t),width:pct(r-l),height:pct(b-t)}}>
   {valid(value)&&handles.map((m,i)=><button type="button" key={m} data-mode={m} aria-label={handleLabels[i]}
    aria-pressed={active===m} onFocus={()=>select(m)} className={'calibration-handle handle-'+m}/>)}
  </div>
  {valid(value)&&<canvas ref={lens} width={128} height={128} className="crop-lens" data-side={active.includes('e')?'left':'right'} aria-label="4× 校正放大镜"/>}
 </div>
}
export function suggest(image){
 const a=document.createElement('canvas'),w=a.width=96,h=a.height=54
 const ctx=a.getContext('2d',{willReadFrequently:true})
 ctx.drawImage(image,0,0,w,h)
 const {data}=ctx.getImageData(0,0,w,h)
 const rows=new Array(h).fill(0),cols=new Array(w).fill(0)
 for(let y=0;y<h;y++)for(let x=0;x<w;x++){
  const i=(y*w+x)*4
  if(Math.max(data[i],data[i+1],data[i+2])>40){rows[y]++;cols[x]++}
 }
 const band=(bins,n)=>{
  const yes=bins.map(v=>v>=n*.12)
  return [yes.indexOf(true),yes.lastIndexOf(true)+1]
 }
 const [l,r]=band(cols,h),[t,b]=band(rows,w)
 return l>=0&&t>=0&&r-l>=w*.4&&b-t>=h*.4?[l/w,t/h,r/w,b/h]:null
}
