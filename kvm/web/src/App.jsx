import {useEffect,useLayoutEffect,useRef,useState} from 'react'
import {FullscreenToolbar} from './FullscreenToolbar'
import {ShortcutPanel} from './ShortcutPanel'
import {ScreenCrop,FULL,valid,suggest} from './ScreenCrop'
import {readSetting as saved,writeSetting as save} from './hooks/browserSettings'
import {createNativeFullscreen} from './hooks/nativeFullscreen'
import {toolbarPixels,toolbarFraction,toolbarDragMoved,validToolbarPosition} from './hooks/toolbarPosition'
import {keyReport,supports,clamp,routeName} from './hid.js'

const exitPositionKey='simple-kvm.capture-exit'
const cursorKey='simple-kvm.local-cursor'
const fillKey='simple-kvm.fill',wheelKey='simple-kvm.wheel',sourceKey='simple-kvm.video-source'
const sizes=['640x480','1280x720','1920x1080','2560x1440','3840x2160']
const sizeKey=id=>'simple-kvm.video-size.'+id
function savedSize(id){const value=saved(sizeKey(id));return sizes.includes(value)?value:''}
function textBytes(n){return n<1024?n+' B':n<1048576?(n/1024).toFixed(1)+' KiB':(n/1048576).toFixed(1)+' MiB'}
export default function App(){
 const [token,setToken]=useState(''),[connecting,setConnecting]=useState(false)
 const [session,setSession]=useState(false),[mock,setMock]=useState(false),[hw,setHW]=useState(null)
 const [sources,setSources]=useState([]),[source,setSource]=useState(''),[size,setSize]=useState(''),[videoPending,setVideoPending]=useState(false),[videoRunning,setVideoRunning]=useState(false)
 const [videoError,setVideoError]=useState(''),[error,setError]=useState(''),[notice,setNotice]=useState('')
 const [full,setFull]=useState(false),[fill,setFill]=useState(()=>saved(fillKey)===true),[grabbed,setGrabbed]=useState(false),[sensitivity,setSensitivity]=useState(()=>{const n=saved(wheelKey);return Number.isInteger(n)&&n>=10&&n<=300?n:100})
 const [showCursor,setShowCursor]=useState(()=>saved(cursorKey)!==false)
 const [frames,setFrames]=useState(0),[fps,setFPS]=useState(0),[bytes,setBytes]=useState(0)
 const [pending,setPending]=useState(false),[draft,setDraft]=useState(null)
 const bezel=useRef(null),screen=useRef(null),canvas=useRef(null),exit=useRef(null),cursor=useRef(null),native=useRef(null),socket=useRef(null),video=useRef(null)
 const ctx=useRef({seq:0,chosen:'',initialVideoList:true,gen:0,running:false,waiting:false,timer:0,keys:new Set(),buttons:0,dw:0,raf:0,grabbed:false,shortcut:0,hw:null,lastPoll:0})
 const c=ctx.current
 const [exitPosition]=useState(()=>{const v=saved(exitPositionKey);return validToolbarPosition(v)?v:{x:1,y:1}})
 const ready=!!hw, hidReady=!!hw?.hidReady
 const send=(type,data={},critical=false)=>{
  const w=(type.startsWith('video')?video:socket).current
  if(w?.readyState!==WebSocket.OPEN||(!critical&&w.bufferedAmount>65536))return false
  w.send(JSON.stringify({type,...data}));return true
 }
 function invalidateVideo(report=true){
  if(report&&c.running)send('videoStop',{},true)
  if(c.grabbed)release()
  c.edit=false;c.bitmap?.close();c.bitmap=null;setDraft(null)
  c.gen++;c.running=false;c.waiting=false;clearTimeout(c.timer)
  setVideoRunning(false);setFrames(0);setFPS(0);setBytes(0)
  const el=canvas.current; el?.getContext('2d')?.clearRect(0,0,el.width,el.height)
 }
 function release(report=true,force=false){
  const had=c.grabbed||c.keys.size||c.buttons||c.shortcut
  c.grabbed=false;c.menu=c.point=null;c.inside=false;c.keys.clear();c.buttons=c.dw=0
  if(cursor.current)cursor.current.hidden=true
  setGrabbed(false); clearTimeout(c.shortcut); c.shortcut=0
  cancelAnimationFrame(c.raf);c.raf=0
  if(report&&(had||force))send('release',{},true)
 }
 function disconnect(){
  release();invalidateVideo();void native.current?.exit()
  clearTimeout(c.reconnect)
  for(const channel of [socket,video]){const w=channel.current;channel.current=null;if(w&&w.readyState<2)w.close()}
  setConnecting(false);setSession(false);setHW(null);setPending(false);setVideoPending(false)
  c.hw=null;c.chosen='';c.initialVideoList=true;c.videoRequest=0
  setSources([]);setSource('');setSize('');setNotice('');setVideoError('')
 }
 function toggleConnection(e){
  e.preventDefault()
  if(connecting)return
  if(session){
   disconnect();setError('');return
  }
  if(!token)return
  disconnect();setError('');setConnecting(true)
  const w=openSocket('/ws')
  socket.current=w;w.binaryType='arraybuffer'
  w.onopen=()=>{if(socket.current===w)send('hello',{token},true)}
  w.onmessage=e=>{if(socket.current===w)receive(e.data)}
  w.onerror=()=>{if(socket.current===w)setError('无法建立控制连接')}
  w.onclose=()=>{if(socket.current===w){disconnect();setError(v=>v||'连接已断开')}}
 }
 const openSocket=path=>new WebSocket((location.protocol==='https:'?'wss:':'ws:')+'//'+location.host+path)
 function connectVideo(key){
  const control=socket.current,w=openSocket('/video')
  video.current=w;w.binaryType='arraybuffer'
  w.onopen=()=>{if(video.current===w)w.send(JSON.stringify({type:'hello',token:key}))}
  w.onmessage=e=>{if(video.current===w)receive(e.data,true)}
  w.onclose=()=>{
   if(video.current!==w||socket.current!==control)return
   video.current=null;invalidateVideo(false);c.chosen='';c.videoRequest=0;c.initialVideoList=true
   setSources([]);setSource('');setSize('');setVideoPending(false);setVideoError('视频连接已断开，正在重连')
   c.reconnect=setTimeout(()=>{if(socket.current===control)connectVideo(key)},750)
  }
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
 function choose(id,size=savedSize(id),remember=true){
  if(!id||c.videoRequest)return
  invalidateVideo()
  setVideoError('')
  c.videoRequest=++c.seq
  c.requested={id,size,remember}
  if(send('videoSelect',{Source:id,size,id:c.videoRequest},true)){setVideoPending(true)}
  else{c.videoRequest=0;setVideoError('连接已断开')}
 }
 const cropKey=()=> 'simple-kvm.crop.'+c.chosen
 function loadCrop(){
  const r=saved(cropKey());return valid(r)?r:FULL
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
   save(cropKey(),value)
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
 function receive(data,isVideo=false){
  if(typeof data!=='string'){if(isVideo)void draw(data);return}
  let r;try{r=JSON.parse(data)}catch{return}
  switch(r.type){
   case 'ready':setConnecting(false);setSession(true);setMock(!!r.mock);send('status');connectVideo(r.videoKey);break
   case 'videoReady':setVideoError('');send('videoList');break
   case 'fatal':if(isVideo)video.current?.close();else{disconnect();setError(r.error)}break
   case 'videoSources':{
    const list=r.sources||[], allowDefault=c.initialVideoList
    c.initialVideoList=false
    setSources(list)
    if(c.chosen&&!list.some(x=>x.id===c.chosen)){
     release();invalidateVideo();c.chosen='';setSource('');setVideoError('原采集设备已断开，请重新选择')
     break
    }
    if(allowDefault&&!c.chosen){
     const preferred=saved(sourceKey)
     if(typeof preferred==='string'&&preferred){
      if(list.some(x=>x.id===preferred))choose(preferred,savedSize(preferred),false)
      else setVideoError('上次的采集设备未连接，请重新选择')
     }else if(r.selected&&list.some(x=>x.id===r.selected))choose(r.selected,savedSize(r.selected),false)
    }
    break
   }
   case 'videoWait':c.waiting=false;requestFrame(35);break
   case 'videoError':invalidateVideo();setVideoError(r.error);send('videoList');break
   case 'result':{
    if(r.action==='videoSelect'){
     if(r.id!==c.videoRequest)return
     const request=c.requested
     c.videoRequest=0;c.requested=null;setVideoPending(false)
     if(r.error){
      c.chosen='';setSource(request.id);setSize(request.size);setVideoError(r.error);return
     }
     c.chosen=r.selected||'';c.crop=loadCrop();setSource(c.chosen);setSize(r.size||'')
     if(c.chosen&&request.remember){save(sourceKey,c.chosen);save(sizeKey(c.chosen),r.size||'')}
     start()
     return
    }
    if(r.id&&r.id===c.action){setPending(false);c.action=0}
    if(r.action==='oledTest')setNotice(r.error?'':'测试图已送达，请检查屏幕四角')
    const old=c.hw;c.hw=r.state||null;setHW(c.hw)
    if(r.error&&(r.action!=='status'||!c.hw)){setError(r.error);if(c.grabbed)release()}
    else if(c.grabbed&&!c.hw?.hidReady)release()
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
 function capture(e){
  if(!c.hw?.hidReady||!c.bitmap||c.grabbed||c.edit)return
  if(e.currentTarget===screen.current&&(e.target!==canvas.current||performance.now()<(c.skipCapture||0)))return
  screen.current.focus({preventScroll:true});c.grabbed=true;setGrabbed(true)
 }
 function shortcut(s){
  if(!c.hw?.hidReady||c.grabbed||c.shortcut||c.edit)return
  if(send('keyboard',keyReport(s.codes))){
   c.shortcut=setTimeout(()=>{c.shortcut=0;send('release',{},true)},90)
  }
 }
 function exitSpace(){
  const button=exit.current,rect=canvas.current?.getBoundingClientRect()
  if(!button||!rect?.width||!rect.height)return
  return {width:rect.width,height:rect.height,toolbarWidth:button.offsetWidth,toolbarHeight:button.offsetHeight}
 }
 function layoutExit(){
  const space=exitSpace()
  if(!space)return
  const pos=toolbarPixels(c.menu?.next||c.exitPosition||exitPosition,space)
  Object.assign(exit.current.style,{left:pos.x+'px',top:pos.y+'px'})
  exit.current.dataset.tip=pos.x<90?'right':'left'
 }
 useLayoutEffect(()=>{
  if(!grabbed||full||!exit.current)return
  layoutExit()
  const observer=new ResizeObserver(layoutExit)
  observer.observe(canvas.current);observer.observe(exit.current)
  return ()=>observer.disconnect()
 },[grabbed,full])
 const changeFill=value=>{setFill(value);save(fillKey,value)}
 const changeSensitivity=value=>{setSensitivity(value);save(wheelKey,value)}
 const toggleCursor=e=>{const value=e.target.checked;setShowCursor(value);save(cursorKey,value)}
 const cursorToggle=()=><label className="checkbox-row"><input type="checkbox" checked={showCursor} onChange={toggleCursor}/>显示本地光标</label>
 useEffect(()=>{
  const v=bezel.current
  native.current=createNativeFullscreen(document,v,x=>{setFull(x);if(!x)release()},setError)
  const key=e=>{
   if(c.edit&&e.code==='Escape'&&e.type==='keydown'){e.preventDefault();endCrop();return}
   if(e.code==='Escape'&&document.fullscreenElement===v){
    e.preventDefault();e.stopPropagation()
    if(e.type==='keydown'&&!e.repeat){
     if(c.grabbed)release()
     else void native.current?.exit()
    }
    return
   }
   if(!c.grabbed||document.activeElement!==screen.current)return
   if(e.code==='Escape'){if(e.type==='keydown')release();return}
   if(!supports(e.code))return
   e.preventDefault();if(e.repeat)return
   if(e.type==='keydown')c.keys.add(e.code);else c.keys.delete(e.code)
   if(!send('keyboard',keyReport(c.keys)))release()
  }
  const point=e=>{
   if(e.target!==canvas.current)return null
   const r=canvas.current.getBoundingClientRect()
   const x=(e.clientX-r.left)/r.width,y=(e.clientY-r.top)/r.height
   return x>=0&&x<=1&&y>=0&&y<=1?{x:Math.round(x*32767),y:Math.round(y*32767)}:null
  }
  const sendMouse=(p,wheel=0)=>{
   if(p&&!send('mouseAbs',{...p,buttons:c.buttons,wheel}))release()
  }
  const schedule=()=>{if(!c.raf)c.raf=requestAnimationFrame(()=>{
   c.raf=0;if(!c.grabbed||!c.inside||c.menu)return
   const wheel=clamp(c.dw)
   c.dw-=wheel;sendMouse(c.point,wheel)
   if(Math.abs(c.dw)>=1)schedule()
  })}
  const press=e=>{
   if(!c.grabbed||e.button<0||e.button>2)return
   const b=[1,4,2][e.button],p=point(e),local=exit.current?.contains(e.target)
   if(e.type==='mousedown'){
    if(local&&!c.buttons){
     if(e.button===0){
      const box=exit.current.getBoundingClientRect()
      c.menu={x:e.clientX,y:e.clientY,dx:e.clientX-box.left,dy:e.clientY-box.top}
      c.dw=0
     }
    }else if(p&&!c.menu){
     c.buttons|=b;c.point=p;sendMouse(p)
    }else return
   }else if(c.menu&&e.button===0){
    const {next}=c.menu;c.menu=null
    exit.current?.classList.remove('virtual-drag')
    if(next){c.exitPosition=next;save(exitPositionKey,next);layoutExit()}
    else if(local){c.skipCapture=performance.now()+350;release()}
   }else if(c.buttons&b){
    c.buttons&=~b
    if(p)c.point=p
    sendMouse(c.point)
   }else return
   e.preventDefault();e.stopPropagation()
  }
  const handlers={
   keydown:key,keyup:key,mousedown:press,mouseup:press,
   focusout:e=>{if(c.grabbed&&e.target===screen.current)release()},
   mousemove:e=>{
    const p=point(e),marker=cursor.current
    if(marker){
     marker.hidden=!p||!!c.menu
     if(p){marker.style.left=p.x/327.67+'%';marker.style.top=p.y/327.67+'%'}
    }
    if(!c.grabbed)return
    const d=c.menu,space=d&&exitSpace()
    if(space&&(d.next||toolbarDragMoved(e.clientX-d.x,e.clientY-d.y))){
     const r=canvas.current.getBoundingClientRect()
     d.next=toolbarFraction(e.clientX-r.left-d.dx,e.clientY-r.top-d.dy,space)
     exit.current.classList.add('virtual-drag');layoutExit()
    }
    c.inside=!!p
    if(p&&!d){c.point=p;schedule()}else c.dw=0
   },
   wheel:e=>{
    if(!c.grabbed||c.menu)return
    const p=point(e);if(!p)return
    e.preventDefault();c.point=p;c.inside=true
    const scale=e.deltaMode===1?3:e.deltaMode===2?1:100
    c.dw=Math.max(-254,Math.min(254,c.dw-e.deltaY/scale*(c.sensitivity??100)/100))
    if(Math.abs(c.dw)>=1)schedule()
   },
   contextmenu:e=>{if(c.grabbed&&point(e))e.preventDefault()},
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
   if(!c.running&&now-(c.videoKeep||0)>650){c.videoKeep=now;send('videoKeep')}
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
    <div className={'screen-container'+(fill&&!draft?' fill-video':'')+(grabbed?' kvm-grabbed':'')+(showCursor?' show-local-cursor':'')} ref={screen} onClick={capture} tabIndex={0}>
     <div className="crt-content">
      {frames===0&&<div className="kvm-signal" role="status">{videoError||(!session?'连接控制端后查看画面':videoRunning?'等待 MJPEG 帧…':sources.length?'请选择采集设备，或点击启动画面':'没有可用的 MJPEG 采集设备')}</div>}
      <div className="video-viewport" hidden={frames===0}><canvas ref={canvas} className="display-surface" aria-label="远程画面" onMouseLeave={()=>{if(cursor.current)cursor.current.hidden=true;c.inside=false;c.dw=0}}/><i ref={cursor} className="kvm-virtual-cursor" hidden aria-hidden="true"/>{grabbed&&!full&&<button ref={exit} type="button" className="kvm-float-exit" aria-label="退出捕获" onClick={e=>{if(!e.detail)release()}}><svg width="16" height="16" viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M9 3H4v14h5m4-11 4 4-4 4m4-4H8"/></svg></button>}{draft&&<ScreenCrop value={draft} onChange={setDraft} source={canvas} apply={()=>{if(valid(draft))endCrop(draft)}}/>}</div>
     </div>
    </div>
    {full&&<FullscreenToolbar fps={fps} captured={grabbed} onDragStart={()=>release()} onSaveFailure={()=>{}}>
     <button className="fullscreen-exit-btn" onClick={()=>changeFill(!fill)}>{fill?'填满':'等比'}</button>
     {cursorToggle()}{cropButtons('fullscreen-exit-btn')}
     {usb(true)}<ShortcutPanel fullscreen disabled={!hidReady||grabbed||!!draft} onSend={shortcut} onRelease={()=>release(true,true)}/>
     <button type="button" className="fullscreen-exit-btn" title="退出全屏 (Esc)" onClick={()=>{release();void native.current?.exit()}}>退出全屏</button>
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
    <div className="kvm-row"><button className="retro-btn" disabled={!c.chosen||videoPending} onClick={()=>videoRunning?invalidateVideo():start()}>{videoRunning?'停止画面':'启动画面'}</button><button className="retro-btn" title="按 Esc 退出全屏" onClick={()=>native.current?.enter()}>全屏</button><label className="checkbox-row"><input type="checkbox" checked={fill} onChange={e=>changeFill(e.target.checked)}/>填满</label></div>
    <div className="source-picker"><select className="quality-select" aria-label="采集分辨率" value={size} disabled={!source||videoPending} onChange={e=>choose(source,e.target.value)}>
     <option value="">默认分辨率</option>
     {sizes.map(x=><option key={x} value={x}>{x.replace('x','×')}</option>)}
    </select>{!full&&cropButtons('retro-btn')}</div>
   </section>}
   <section className="panel-group lcd-panel">
    {[['视频','MJPEG / WS'],['帧数',frames],['FPS',fps.toFixed(1)],['数据',textBytes(bytes)]].map(([label,value])=><div key={label} className="lcd-row"><span>{label}</span><span className="lcd-value">{value}</span></div>)}
   </section>
   {error&&<div className="panel-group log-entry error" role="status">{error}</div>}
   <section className="panel-group kvm-stack">
    <small>{hidReady?'键鼠已应答':'键鼠待验证'}</small>
    <div className="kvm-row"><button className="retro-btn" disabled={!hidReady||!frames||grabbed||!!draft} onClick={capture}>捕获键鼠</button>
     <button className="retro-btn" disabled={!ready} onClick={()=>release(true,true)}>释放输入</button>
     {ready&&!hidReady&&<button className="retro-btn" disabled={pending} onClick={()=>act('release')}>检查键鼠连接</button>}</div>
    <ShortcutPanel disabled={!hidReady||grabbed||!!draft} onSend={shortcut} onRelease={()=>release(true,true)}/>
    <div className="kvm-row kvm-pointer-settings">{cursorToggle()}<label className="checkbox-row">滚轮 {sensitivity}% <input aria-label="滚轮灵敏度" type="range" min="10" max="300" value={sensitivity} onChange={e=>changeSensitivity(Number(e.target.value))}/></label></div>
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
