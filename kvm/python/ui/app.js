'use strict'
const $=id=>document.getElementById(id)
const box=$('video'), canvas=$('screen'), signal=$('signal'), src=$('source'), error=$('error')
const ctx=canvas.getContext('2d',{alpha:false}), keys=new Map()
const shortcuts=Array.from(document.querySelectorAll('[data-key]'))
const routes=Array.from(document.querySelectorAll('[data-route]'))
let ws, video, state, chosen='', sourceRequest=0, id=0, initial=true, online=false, running=false, awaiting=false
let generation=0, next, grabbed=false, buttons=0, point=null, inside=false, wheel=0, timer=0, shortcut=0
let frames=0, started=0
function send(type, payload={}, critical=false){
 const conn=type.startsWith('video')?video:ws
 if(conn?.readyState!==WebSocket.OPEN||(!critical&&conn.bufferedAmount>65536))return false
 conn.send(JSON.stringify({type,...payload}));return true
}
function report(message){error.textContent=message||''}
function status(){
 $('state').textContent=state?(state.hidReady?'J1 已连接 · 键鼠已应答':'J1 已连接 · 键鼠待验证'):(online?'等待 J1':'未连接')
 $('capture').disabled=!state?.hidReady||canvas.hidden||grabbed
 shortcuts.forEach(b=>b.disabled=!state?.hidReady||grabbed)
 routes.forEach(b=>{b.disabled=!state?.switchAvailable;b.setAttribute('aria-pressed',+b.dataset.route===state?.route)})
 $('release').disabled=!online
 ;['oled-init','oled-on','oled-off','oled-test'].forEach(i=>$(i).disabled=!state)
}
function release(force=false){
 const had=grabbed||keys.size||buttons||shortcut
 grabbed=inside=false;point=null;keys.clear();buttons=wheel=0
 cancelAnimationFrame(timer);timer=0
 clearTimeout(shortcut);shortcut=0
 if(force||had)send('release',{},true)
 box.classList.remove('grabbed')
 status()
}
function stop(text='画面已停止', notify=true){
 if(running&&notify)send('videoStop')
 generation++;running=awaiting=false;clearTimeout(next)
 if(grabbed)release();canvas.hidden=true;status();signal.hidden=false;signal.textContent=text;$('play').textContent='启动画面';$('stats').textContent=''
}
function request(delay=0){
 clearTimeout(next)
 if(!running||awaiting)return
 next=setTimeout(()=>{
  if(!running||awaiting)return
  if(send('video'))awaiting=true
  else request(50)
 },delay)
}
function start(){
 if(!chosen||running||sourceRequest)return
 generation++;running=true;awaiting=false
 frames=0;started=performance.now()
 signal.textContent='等待 MJPEG 帧…';$('play').textContent='停止画面'
 request()
}
function select(idValue){
 if(!idValue||sourceRequest)return
 stop()
 const seq=++id
 if(send('videoSelect',{Source:idValue,id:seq})){sourceRequest=seq;src.disabled=true}
}
async function draw(data){
 if(!running||!awaiting)return
 awaiting=false
 const gen=generation
 let bitmap
 try{
  bitmap=await createImageBitmap(new Blob([data],{type:'image/jpeg'}))
  if(gen!==generation||!running)return
  if(canvas.width!==bitmap.width||canvas.height!==bitmap.height){canvas.width=bitmap.width;canvas.height=bitmap.height}
  ctx.drawImage(bitmap,0,0)
  canvas.hidden=false;signal.hidden=true;status()
  frames++
  const elapsed=performance.now()-started
  $('stats').textContent=canvas.width+'×'+canvas.height+' · '+(frames*1000/Math.max(1,elapsed)).toFixed(1)+' fps'
 }catch{if(gen===generation)stop('无法解码 MJPEG')}
 finally{bitmap?.close();if(gen===generation)request()}
}
function close(){
 release();stop('请连接控制端')
 const old=ws,stream=video;ws=video=null;if(old&&old.readyState<2)old.close();if(stream&&stream.readyState<2)stream.close()
 initial=true;chosen='';sourceRequest=0;state=null;online=false
 $('panel').hidden=true;connectionButton();status()
}
function connectionButton(){
 $('connect').textContent=online?'断开连接':ws?'连接中…':'连接'
 $('connect').disabled=!!ws&&!online
 $('token').disabled=!!ws
}
function openVideo(key){
 const primary=ws,w=new WebSocket((location.protocol==='https:'?'wss:':'ws:')+'//'+location.host+'/video')
 video=w;w.binaryType='arraybuffer'
 w.onopen=()=>{if(video===w)w.send(JSON.stringify({type:'hello',token:key}))}
 w.onmessage=e=>{if(video===w)receive(e.data)}
 w.onclose=()=>{if(video===w){
  video=null;release();stop('视频连接中断，正在重连',false);chosen='';sourceRequest=0;initial=true
  setTimeout(()=>{if(ws===primary)openVideo(key)},750)
 }}
}
function receive(data){
 if(typeof data!=='string'){void draw(data);return}
 const m=JSON.parse(data)
 if(m.type==='ready'){
  online=true;$('panel').hidden=false;connectionButton();status()
  send('status');openVideo(m.videoKey)
 } else if(m.type==='videoReady'){send('videoList')}
 else if(m.type==='fatal'){close();report(m.error)}
 else if(m.type==='videoSources'){
  const list=m.sources||[], wasInitial=initial;initial=false
  src.replaceChildren(new Option('请选择采集设备',''),...list.map(x=>new Option(x.label+(x.node?' · '+x.node:''),x.id)))
  if(chosen&&!list.some(x=>x.id===chosen)){
   release();stop('原采集设备已断开，请重新选择');chosen=''
  }else if(wasInitial&&m.selected&&list.some(x=>x.id===m.selected))select(m.selected)
  src.value=chosen;src.disabled=!!sourceRequest
 }else if(m.type==='videoWait'){awaiting=false;request(35)}
 else if(m.type==='videoError'){stop(m.error);send('videoList')}
 else if(m.type==='result'){
  if(m.action==='videoSelect'){
   if(m.id!==sourceRequest)return
   sourceRequest=0;src.disabled=false
   if(m.error){src.value=chosen;report(m.error);return}
   chosen=m.selected;src.value=chosen;report('');start();return
  }
  state=m.state||null;status()
  if(!state?.hidReady&&grabbed)release()
  if(m.error)report(m.error);else if(m.action==='oledTest')report('OLED 测试图已送达')
 }
}
$('login').onsubmit=e=>{
 e.preventDefault();if(online){close();report('');return}if(ws)return
 const token=$('token').value
 report('')
 const w=new WebSocket((location.protocol==='https:'?'wss:':'ws:')+'//'+location.host+'/ws')
 ws=w;w.binaryType='arraybuffer';connectionButton()
 w.onopen=()=>{if(ws===w)send('hello',{token})}
 w.onmessage=e=>{if(ws===w)receive(e.data)}
 w.onclose=()=>{if(ws===w){close();report('控制连接已断开')}}
}
const launch=/^#launch=([a-f0-9]{48})$/.exec(location.hash)
if(launch){
 history.replaceState(history.state,'',location.pathname+location.search)
 fetch('/_local/launch-token',{method:'POST',headers:{'X-KVM-Launch':launch[1]},cache:'no-store'})
 .then(r=>r.ok?r.json():null).then(x=>{if(x?.token&&!$('token').value)$('token').value=x.token}).catch(()=>{})
}
$('refresh').onclick=()=>send('videoList')
src.onchange=()=>select(src.value)
$('play').onclick=()=>running?stop():start()
$('fill').onchange=()=>box.classList.toggle('fill',$('fill').checked)
$('fullscreen').onclick=()=>{if(document.fullscreenElement)document.exitFullscreen();else box.requestFullscreen().catch(()=>report('无法进入全屏'))}
function capture(e){
 if(!state?.hidReady||canvas.hidden||grabbed||(e.currentTarget===box&&!pointAt(e)))return
 box.focus({preventScroll:true});grabbed=true;box.classList.add('grabbed');status()
}
$('capture').onclick=capture;box.onclick=capture;$('release').onclick=()=>release(true)
routes.forEach(b=>b.onclick=()=>send('switch',{route:+b.dataset.route}))
$('oled-init').onclick=()=>send('oledInit')
$('oled-on').onclick=()=>send('oledPower',{enabled:true})
$('oled-off').onclick=()=>send('oledPower',{enabled:false})
$('oled-test').onclick=()=>send('oledTest')
shortcuts.forEach(b=>b.onclick=()=>{
 if(!state?.hidReady||grabbed||shortcut)return
 const [mod,key]=b.dataset.key.split(',').map(Number)
 if(send('keyboard',{modifiers:mod,keys:[key]}))shortcut=setTimeout(()=>{shortcut=0;send('release',{},true)},110)
})
const mods=['ControlLeft','ShiftLeft','AltLeft','MetaLeft','ControlRight','ShiftRight','AltRight','MetaRight']
const table=new Map()
const codes=('Enter Escape Backspace Tab Space Minus Equal BracketLeft BracketRight Backslash # Semicolon Quote Backquote Comma Period Slash CapsLock F1 F2 F3 F4 F5 F6 F7 F8 F9 F10 F11 F12 PrintScreen ScrollLock Pause Insert Home PageUp Delete End PageDown ArrowRight ArrowLeft ArrowDown ArrowUp NumLock NumpadDivide NumpadMultiply NumpadSubtract NumpadAdd NumpadEnter Numpad1 Numpad2 Numpad3 Numpad4 Numpad5 Numpad6 Numpad7 Numpad8 Numpad9 Numpad0 NumpadDecimal IntlBackslash ContextMenu').split(' ')
codes.forEach((k,i)=>table.set(k,40+i))
for(let i=0;i<26;i++)table.set('Key'+String.fromCharCode(65+i),4+i)
for(let i=0;i<10;i++)table.set('Digit'+((i+1)%10),30+i)
function keyboard(){
 let mod=0;const pressed=[]
 for(const [code,key] of keys){const i=mods.indexOf(code);if(i>=0)mod|=1<<i;else if(key)pressed.push(key)}
 send('keyboard',{modifiers:mod,keys:pressed.length<=6?pressed:[]})
}
const step=v=>Math.max(-127,Math.min(127,Math.trunc(v)))
function pointAt(e){
 if(e.target!==canvas)return null
 const r=canvas.getBoundingClientRect(), fit=Math.min(r.width/canvas.width,r.height/canvas.height)
 const fill=box.classList.contains('fill'),w=fill?r.width:canvas.width*fit,h=fill?r.height:canvas.height*fit
 const x=(e.clientX-r.left-(r.width-w)/2)/w,y=(e.clientY-r.top-(r.height-h)/2)/h
 return x>=0&&x<=1&&y>=0&&y<=1?{x:Math.round(x*32767),y:Math.round(y*32767)}:null
}
function mouse(w=0){if(point&&!send('mouseAbs',{...point,wheel:w,buttons}))release()}
function move(){
 timer=0;if(!grabbed||!inside)return
 const w=step(wheel);wheel-=w;mouse(w)
 if(grabbed&&Math.abs(wheel)>=1)timer=requestAnimationFrame(move)
}
box.addEventListener('blur',()=>{if(grabbed)release()})
for(const type of ['keydown','keyup'])document.addEventListener(type,e=>{
 if(!grabbed)return
 if(e.code==='Escape'){release();return}
 e.preventDefault();e.stopPropagation()
 if(type==='keydown'){if(e.repeat)return;keys.set(e.code,table.get(e.code))}else keys.delete(e.code)
 keyboard()
},true)
for(const type of ['mousedown','mouseup'])document.addEventListener(type,e=>{
 if(!grabbed)return
 const bit=[1,4,2][e.button],p=pointAt(e)
 if(!bit)return
 if(type==='mousedown'){
  if(!p)return
  buttons|=bit
 }else{
  if(!(buttons&bit))return
  buttons&=~bit
 }
 if(p)point=p
 e.preventDefault();e.stopPropagation();mouse()
},true)
document.addEventListener('mousemove',e=>{
 if(!grabbed)return
 const p=pointAt(e);inside=!!p
 if(p){point=p;if(!timer)timer=requestAnimationFrame(move)}else wheel=0
})
document.addEventListener('wheel',e=>{
 const p=grabbed&&pointAt(e)
 if(!p)return
 e.preventDefault();point=p;inside=true;wheel-=Math.sign(e.deltaY)
 if(!timer)timer=requestAnimationFrame(move)
},{passive:false})
document.addEventListener('contextmenu',e=>{if(grabbed&&pointAt(e))e.preventDefault()})
window.addEventListener('blur',()=>release())
document.addEventListener('visibilitychange',()=>{if(document.hidden)release()})
window.addEventListener('pagehide',close)
let poll=0
setInterval(()=>{if(online&&++poll%4===0&&!running)send('videoKeep');if(online&&(grabbed||shortcut||poll%4===0))send('status')},160)
status()
