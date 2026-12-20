import {useEffect,useRef,useState} from 'react'
import {FullscreenToolbar} from './FullscreenToolbar'
import {ShortcutPanel} from './ShortcutPanel'
import {ScreenCrop,FULL,valid,suggest} from './ScreenCrop'
import {createNativeFullscreen} from './hooks/nativeFullscreen'
import {keyReport,supports,clamp,routeName} from './hid.js'

function textBytes(n){return n<1024?n+' B':n<1048576?(n/1024).toFixed(1)+' KiB':(n/1048576).toFixed(1)+' MiB'}
export default function App(){
 const [token,setToken]=useState(''),[connecting,setConnecting]=useState(false)
 const [session,setSession]=useState(false),[mock,setMock]=useState(false),[hw,setHW]=useState(null)
 const [sources,setSources]=useState([]),[source,setSource]=useState(''),[videoPending,setVideoPending]=useState(false),[videoRunning,setVideoRunning]=useState(false)
 const [videoError,setVideoError]=useState(''),[error,setError]=useState(''),[notice,setNotice]=useState('')
 const [full,setFull]=useState(false),[fill,setFill]=useState(false),[grabbed,setGrabbed]=useState(false),[sensitivity,setSensitivity]=useState(100)
 const [frames,setFrames]=useState(0),[fps,setFPS]=useState(0),[bytes,setBytes]=useState(0)
 const [pending,setPending]=useState(false),[draft,setDraft]=useState(null)
 const bezel=useRef(null),screen=useRef(null),canvas=useRef(null),native=useRef(null),socket=useRef(null)
 const ctx=useRef({seq:0,chosen:'',initialVideoList:true,gen:0,running:false,waiting:false,timer:0,keys:new Set(),buttons:0,dx:0,dy:0,dw:0,raf:0,grabbed:false,shortcut:0,hw:null,lastPoll:0})
 const c=ctx.current
 const ready=!!hw, hidReady=!!hw?.hidReady
 const send=(type,data={},critical=false)=>{
  const w=socket.current
  if(w?.readyState!==WebSocket.OPEN||(!critical&&w.bufferedAmount>65536))return false
  w.send(JSON.stringify({type,...data}));return true
 }
 function invalidateVideo(report=true){
  if(report&&c.running)send('videoStop',{},true)
  c.edit=false;c.bitmap?.close();c.bitmap=null;setDraft(null)
  c.gen++;c.running=false;c.waiting=false;clearTimeout(c.timer)
  setVideoRunning(false);setFrames(0);setFPS(0);setBytes(0)
  const el=canvas.current; el?.getContext('2d')?.clearRect(0,0,el.width,el.height)
 }
 function release(report=true,force=false){
  const had=c.grabbed||c.keys.size||c.buttons||c.shortcut
  c.grabbed=false;c.keys.clear();c.buttons=c.dx=c.dy=c.dw=0
  setGrabbed(false); clearTimeout(c.shortcut); c.shortcut=0
  cancelAnimationFrame(c.raf);c.raf=0
  if(report&&(had||force))send('release',{},true)
  if(document.pointerLockElement===screen.current)document.exitPointerLock()
 }
 function disconnect(){
  release();invalidateVideo();void native.current?.exit()
  const w=socket.current;socket.current=null
  if(w&&w.readyState<2)w.close()
  setConnecting(false);setSession(false);setHW(null);setPending(false);setVideoPending(false)
  c.hw=null;c.chosen='';c.initialVideoList=true;c.videoRequest=0
  setSources([]);setSource('');setNotice('');setVideoError('')
 }
 function toggleConnection(e){
  e.preventDefault()
  if(connecting)return
  if(session){
   disconnect();setError('');return
  }
  if(!token)return
  disconnect();setError('');setConnecting(true)
  const w=new WebSocket((location.protocol==='https:'?'wss:':'ws:')+'//'+location.host+'/ws')
  socket.current=w;w.binaryType='arraybuffer'
  w.onopen=()=>{if(socket.current===w)send('hello',{token},true)}
  w.onmessage=e=>{if(socket.current===w)receive(e.data)}
  w.onerror=()=>{if(socket.current===w)setError('无法建立控制连接')}
  w.onclose=()=>{if(socket.current===w){disconnect();setError(v=>v||'连接已断开')}}
 }
 function requestFrame(delay=0){
  clearTimeout(c.timer)
  if(!c.running||c.waiting)return
  const gen=c.gen
  c.timer=setTimeout(()=>{
   if(!c.running||c.gen!==gen||c.waiting)return
   if(send('video'))c.waiting=true
   else requestFrame(70)
  },delay)
 }
 function start(){
  if(!c.chosen||c.running)return
  c.running=true;c.waiting=false;c.rateFrames=0;c.rateStart=performance.now()
  setVideoError('');setVideoRunning(true);requestFrame()
 }
 function choose(id){
  if(!id||c.videoRequest)return
  invalidateVideo()
  setVideoError('')
  c.videoRequest=++c.seq
  if(send('videoSelect',{Source:id,id:c.videoRequest},true)){setVideoPending(true)}
  else{c.videoRequest=0;setVideoError('连接已断开')}
 }
 const cropKey=()=> 'simple-kvm.crop.'+c.chosen
 function loadCrop(){
  try{const r=JSON.parse(localStorage.getItem(cropKey()));return valid(r)?r:FULL}catch{return FULL}
 }
 function paint(){
  const bmp=c.bitmap,cv=canvas.current
  if(!bmp||!cv)return
  const [l,t,r,b]=!c.edit&&c.crop?c.crop:FULL
  const x=Math.round(bmp.width*l),y=Math.round(bmp.height*t)
  const w=Math.max(1,Math.round(bmp.width*r)-x),h=Math.max(1,Math.round(bmp.height*b)-y)
  if(cv.width!==w||cv.height!==h){cv.width=w;cv.height=h}
  cv.parentElement.style.setProperty('--video-aspect',w/h)
  cv.getContext('2d',{alpha:false}).drawImage(bmp,x,y,w,h,0,0,w,h)
 }
 function startCrop(){
  if(!c.bitmap||c.edit)return
  release(true,true);c.edit=true;setDraft(c.crop||FULL);paint()
 }
 function endCrop(value){
  if(value&&valid(value)){
   c.crop=value
   try{localStorage.setItem(cropKey(),JSON.stringify(value))}catch{}
  }
  c.edit=false;setDraft(null);paint()
 }
 const cropButtons=style=>draft?<div className="kvm-row">
  <button className={style} onClick={()=>setDraft((c.bitmap&&suggest(c.bitmap))||draft)}>识别黑边</button>
  <button className={style} disabled={!valid(draft)} onClick={()=>endCrop(draft)}>应用校正</button>
  <button className={style} onClick={()=>endCrop(FULL)}>恢复原始</button>
  <button className={style} onClick={()=>endCrop()}>取消</button>
  <small>点选边角后用方向键微调，Shift 加速</small>
 </div>:<button className={style} disabled={!frames||videoPending} onClick={startCrop}>屏幕校正</button>
 async function draw(data){
  if(!c.running||!c.waiting)return
  c.waiting=false
  const gen=c.gen
  let bmp
  try{
   bmp=await createImageBitmap(new Blob([data],{type:'image/jpeg'}))
   if(gen!==c.gen||!c.running||!canvas.current)return
   c.bitmap?.close();c.bitmap=bmp;bmp=null;paint()
   setFrames(f=>f+1);setBytes(b=>b+data.byteLength);c.rateFrames++
   const elapsed=performance.now()-c.rateStart
   if(elapsed>=1000){setFPS(c.rateFrames*1000/elapsed);c.rateFrames=0;c.rateStart=performance.now()}
  }catch{
   if(gen===c.gen){invalidateVideo();setVideoError('浏览器无法解码 MJPEG 帧')}
  }finally{
   bmp?.close();if(gen===c.gen)requestFrame()
  }
 }
 function receive(data){
  if(typeof data!=='string'){void draw(data);return}
  let r;try{r=JSON.parse(data)}catch{return}
  switch(r.type){
   case 'ready':setConnecting(false);setSession(true);setMock(!!r.mock);send('status');send('videoList');break
   case 'fatal':disconnect();setError(r.error);break
   case 'videoSources':{
    const list=r.sources||[], allowDefault=c.initialVideoList
    c.initialVideoList=false
    setSources(list)
    if(c.chosen&&!list.some(x=>x.id===c.chosen)){
     release();invalidateVideo();c.chosen='';setSource('');setVideoError('原采集设备已断开，请重新选择')
     break
    }
    if(allowDefault&&!c.chosen&&r.selected&&list.some(x=>x.id===r.selected))choose(r.selected)
    break
   }
   case 'videoWait':c.waiting=false;requestFrame(35);break
   case 'videoError':invalidateVideo();setVideoError(r.error);send('videoList');break
   case 'result':{
    if(r.action==='videoSelect'){
     if(r.id!==c.videoRequest)return
     c.videoRequest=0;setVideoPending(false)
     if(r.error){setVideoError(r.error);return}
     c.chosen=r.selected||'';c.crop=loadCrop();setSource(c.chosen);start()
     return
    }
    if(r.id&&r.id===c.action){setPending(false);c.action=0}
    if(r.action==='oledTest')setNotice(r.error?'':'测试图已送达，请检查屏幕四角')
    const old=c.hw;c.hw=r.state||null;setHW(c.hw)
    if(r.error&&(r.action!=='status'||!c.hw)){setError(r.error);if(c.grabbed)release()}
    else if(!r.error&&(r.id||(!old&&c.hw)))setError('')
    break
   }
  }
 }
 function act(type,data={}){
  if(c.action)return
  const id=++c.seq
  if(send(type,{...data,id})){c.action=id;setPending(true)}
 }
 async function capture(){
  if(!c.hw?.hidReady||c.grabbed||c.edit)return
  try{await screen.current.requestPointerLock()}catch{setError('浏览器拒绝捕获鼠标')}
 }
 function shortcut(s){
  if(!c.hw?.hidReady||c.grabbed||c.shortcut||c.edit)return
  if(send('keyboard',keyReport(s.codes))){
   c.shortcut=setTimeout(()=>{c.shortcut=0;send('release',{},true)},90)
  }
 }
 useEffect(()=>{
  const v=bezel.current
  native.current=createNativeFullscreen(document,v,x=>{setFull(x);if(!x)release()},setError)
  const lock=()=>{
   if(document.pointerLockElement===screen.current){
    if(!c.hw?.hidReady||c.edit){document.exitPointerLock();return}
    c.grabbed=true;setGrabbed(true)
   }else if(c.grabbed)release()
  }
  const key=e=>{
   if(c.edit&&e.code==='Escape'&&e.type==='keydown'){e.preventDefault();endCrop();return}
   if(!c.grabbed||e.code==='Escape'||!supports(e.code))return
   e.preventDefault();if(e.repeat)return
   if(e.type==='keydown')c.keys.add(e.code);else c.keys.delete(e.code)
   if(!send('keyboard',keyReport(c.keys)))release()
  }
  const sendMouse=()=>{
   const x=clamp(c.dx),y=clamp(c.dy),wheel=clamp(c.dw)
   if(!send('mouse',{buttons:c.buttons,x,y,wheel})){release();return}
   c.dx-=x;c.dy-=y;c.dw-=wheel
  }
  const flush=()=>{c.raf=0;if(!c.grabbed)return;sendMouse();if(Math.max(Math.abs(c.dx),Math.abs(c.dy),Math.abs(c.dw))>=1)c.raf=requestAnimationFrame(flush)}
  const bounded=x=>Math.max(-254,Math.min(254,x))
  const press=e=>{if(!c.grabbed||e.button<0||e.button>2)return;e.preventDefault();const b=[1,4,2][e.button];if(e.type==='mousedown')c.buttons|=b;else c.buttons&=~b;sendMouse()}
  const handlers={
   pointerlockchange:lock,keydown:key,keyup:key,mousedown:press,mouseup:press,
   mousemove:e=>{if(!c.grabbed)return;c.dx=bounded(c.dx+e.movementX);c.dy=bounded(c.dy+e.movementY);if(!c.raf)c.raf=requestAnimationFrame(flush)},
   wheel:e=>{if(!c.grabbed)return;e.preventDefault();const unit=e.deltaMode===1?3:e.deltaMode===2?1:100;c.dw=bounded(c.dw-e.deltaY/unit*(c.sensitivity??100)/100);if(Math.abs(c.dw)>=1&&!c.raf)c.raf=requestAnimationFrame(flush)},
   contextmenu:e=>{if(c.grabbed)e.preventDefault()},
   visibilitychange:()=>{if(document.hidden)release()}
  }
  const blur=()=>release()
  const hide=()=>disconnect()
  for(const [event,fn] of Object.entries(handlers))document.addEventListener(event,fn,{capture:true,passive:false})
  window.addEventListener('blur',blur);window.addEventListener('pagehide',hide)
  const poll=setInterval(()=>{
   if(socket.current?.readyState!==WebSocket.OPEN||!c.authenticated)return
   const now=performance.now()
   if(c.grabbed||c.shortcut||now-c.lastPoll>=650){c.lastPoll=now;if(!send('status')&&c.grabbed)release()}
  },170)
  return ()=>{
   clearInterval(poll);for(const [event,fn] of Object.entries(handlers))document.removeEventListener(event,fn,true)
   window.removeEventListener('blur',blur);window.removeEventListener('pagehide',hide)
   native.current?.dispose();disconnect()
  }
 },[])
 useEffect(()=>{
  const launch=/^#launch=([a-f0-9]{48})$/.exec(location.hash)
  if(!launch)return
  history.replaceState(history.state,'',location.pathname+location.search)
  const controller=new AbortController()
  fetch('/_local/launch-token',{
   method:'POST',headers:{'X-KVM-Launch':launch[1]},cache:'no-store',signal:controller.signal
  }).then(r=>r.ok?r.json():null).then(data=>{
   if(!controller.signal.aborted&&typeof data?.token==='string')setToken(current=>current||data.token)
  }).catch(()=>{}) // Manual entry remains available if the launch code expires.
  return ()=>controller.abort()
 },[])
 useEffect(()=>{c.authenticated=session;if(!session)c.action=0},[session])
 useEffect(()=>{c.sensitivity=sensitivity},[sensitivity])
 const usb=(fullscreen=false)=><section className={'usb-switch-panel'+(fullscreen?' usb-switch-fullscreen':'')} aria-label="USB 设备切换">
  {!fullscreen&&<div className="usb-switch-heading">USB-A 外设切换</div>}
  <div className="usb-switch-actions">{[1,2,0].map(s=><button type="button" key={s} className={(fullscreen?'fullscreen-exit-btn':'retro-btn')+(hw?.route===s?' active':'')} aria-pressed={hw?.route===s} disabled={!ready||pending||!hw.switchAvailable||hw.route===s} onClick={()=>act('switch',{route:s})}>{routeName(s)}</button>)}</div>
  {!fullscreen&&<small>仅切换数据，USB-A 仍供电。存储设备先安全弹出。</small>}
 </section>
 const refresh=()=>send('videoList')
 return <main className="main-console">
  <section className="monitor-unit"><div className="monitor-casing">
   <div className="monitor-bezel-inner" ref={bezel}>
    <div className={'screen-container'+(fill&&!draft?' fill-video':'')+(grabbed?' kvm-grabbed':'')} ref={screen} onClick={capture} tabIndex={0}>
     <div className="crt-content">
      {frames===0&&<div className="kvm-signal" role="status">{videoError||(!session?'连接控制端后查看画面':videoRunning?'等待 MJPEG 帧…':sources.length?'请选择采集设备，或点击启动画面':'没有可用的 MJPEG 采集设备')}</div>}
      <div className="video-viewport" hidden={frames===0}><canvas ref={canvas} className="display-surface" aria-label="远程画面"/>{draft&&<ScreenCrop value={draft} onChange={setDraft} source={canvas} apply={()=>{if(valid(draft))endCrop(draft)}}/>}</div>
     </div>
     {grabbed&&<span className="kvm-grab-label">输入已捕获 · Esc 退出</span>}
    </div>
    {full&&<FullscreenToolbar fps={fps} onDragStart={()=>release()} onSaveFailure={()=>{}}>
     <button className="fullscreen-exit-btn" onClick={()=>setFill(x=>!x)}>{fill?'填满':'等比'}</button>
     {cropButtons('fullscreen-exit-btn')}
     {usb(true)}<ShortcutPanel fullscreen disabled={!hidReady||grabbed||!!draft} onSend={shortcut} onRelease={()=>release(true,true)}/>
     <button className="fullscreen-exit-btn" onClick={()=>native.current?.exit()}>退出全屏</button>
    </FullscreenToolbar>}
   </div>
  </div></section>
  <aside className="control-tower" aria-label="控制面板">
   <section className="panel-group power-section">
    <div className="kvm-leds">{[['red','CTRL',ready],['green','MJPEG',frames>0],['blue','HID',hidReady]].map(([color,name,on])=><div key={name} className="led-indicator"><span className={'led led-'+color+(on?' on':'')}/><span>{name}</span></div>)}</div>
    <strong className="kvm-link">{mock?'模拟 · ':''}{ready?'J1 已连接':session?'等待 J1':'未连接'}</strong>
   </section>
   <form className="panel-group kvm-stack" onSubmit={toggleConnection}>
    <label className="panel-label" htmlFor="token">访问令牌</label>
    <input className="token-input" id="token" type="password" autoComplete="off" value={token} onChange={e=>setToken(e.target.value)} maxLength={256} disabled={connecting||session} required/>
    <button id="ctrl-connection" className="retro-btn" disabled={connecting}>{connecting?'连接中…':session?'断开连接':'连接'}</button>
   </form>
   {session&&<section className="panel-group kvm-stack">
    <label className="panel-label" htmlFor="video-source">视频输入设备</label>
    <div className="source-picker"><select className="quality-select" id="video-source" value={source} disabled={videoPending||!sources.length} onChange={e=>choose(e.target.value)}>
     <option value="" disabled>{sources.length?'请选择采集卡':'没有可用设备'}</option>
     {sources.map(s=><option value={s.id} key={s.id}>{s.label}{s.node?' · '+s.node:''}</option>)}
    </select><button className="retro-btn" onClick={refresh} disabled={videoPending}>刷新设备</button></div>
    <div className="kvm-row"><button className="retro-btn" disabled={!source||videoPending} onClick={()=>videoRunning?invalidateVideo():start()}>{videoRunning?'停止画面':'启动画面'}</button><button className="retro-btn" onClick={()=>native.current?.enter()}>全屏</button><label className="checkbox-row"><input type="checkbox" checked={fill} onChange={e=>setFill(e.target.checked)}/>填满</label></div>
    {!full&&cropButtons('retro-btn')}
   </section>}
   <section className="panel-group lcd-panel">
    {[['视频','MJPEG / WS'],['帧数',frames],['FPS',fps.toFixed(1)],['数据',textBytes(bytes)]].map(([label,value])=><div key={label} className="lcd-row"><span>{label}</span><span className="lcd-value">{value}</span></div>)}
   </section>
   {error&&<div className="panel-group log-entry error" role="status">{error}</div>}
   <section className="panel-group kvm-stack">
    <small>{hidReady?'键鼠已应答':'键鼠待验证'}</small>
    <div className="kvm-row"><button className="retro-btn" disabled={!hidReady||grabbed||!!draft} onClick={capture}>捕获键鼠</button>
     <button className="retro-btn" disabled={!ready} onClick={()=>release(true,true)}>释放输入</button>
     {ready&&!hidReady&&<button className="retro-btn" disabled={pending} onClick={()=>act('release')}>检查键鼠连接</button>}</div>
    <ShortcutPanel disabled={!hidReady||grabbed||!!draft} onSend={shortcut} onRelease={()=>release(true,true)}/>
    <label className="checkbox-row">滚轮 {sensitivity}% <input aria-label="滚轮灵敏度" type="range" min="10" max="300" value={sensitivity} onChange={e=>setSensitivity(Number(e.target.value))}/></label>
   </section>
   <section className="panel-group">{usb()}</section>
   <section className="panel-group kvm-stack">
    <div>OLED <small>{hw?.oledReady?(hw.oledOn?'已开启':'已关闭'):'未初始化'}</small></div>
    <div className="kvm-row"><button className="retro-btn" disabled={!ready||pending} onClick={()=>act('oledInit')}>初始化</button>
     <button className="retro-btn" disabled={!ready||pending} onClick={()=>act('oledTest')}>显示测试图</button>
     <button className="retro-btn" disabled={!ready||pending||!hw?.oledReady} onClick={()=>act('oledPower',{enabled:!hw.oledOn})}>{hw?.oledOn?'关屏':'开屏'}</button></div>
    {notice&&<small role="status">{notice}</small>}
   </section>
  </aside>
 </main>
}
