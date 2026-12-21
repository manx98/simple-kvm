// Use a local Chromium binary and an external playwright-core installation:
// PLAYWRIGHT_ROOT=/path/to/node_modules/playwright-core node tests/browser-smoke.cjs
const { chromium } = require(process.env.PLAYWRIGHT_ROOT || 'playwright-core')
const { spawn } = require('node:child_process')
const { mkdtempSync, writeFileSync, rmSync } = require('node:fs')
const { tmpdir } = require('node:os')
const { join } = require('node:path')
const assert = require('node:assert/strict')
const dir = mkdtempSync(join(tmpdir(),'simple-kvm-web-'))
const tokenFile = join(dir,'token')
const token = 'local-automated-test-not-a-real-token'
writeFileSync(tokenFile,token,{mode:0o600})
const port=process.env.KVM_TEST_PORT||'28780'
const url='http://127.0.0.1:'+port
const hardware=process.env.KVM_REAL==='1'
const realVideo=process.env.KVM_REAL_VIDEO==='1'
const noVideo=hardware||realVideo||process.env.KVM_SKIP_VIDEO==='1'
const pyz=process.env.KVM_PYZ
assert(pyz,'Set KVM_PYZ to the Python client package; see kvm/README.md')
const child=spawn(process.env.PYTHON||'python3',
 [pyz,...(hardware||realVideo?[]:['--mock']),'--listen','127.0.0.1:'+port,'--token-file',tokenFile,'--no-browser'],
 {stdio:['ignore','pipe','pipe']})
let log=''
child.stderr.setEncoding('utf8').on('data',s=>log+=s)
child.stdout?.setEncoding('utf8').on('data',s=>log+=s)
let browser
async function test(){
  for(let i=0;!log.includes('Simple KVM '+url)&&i<100;i++){
    if(child.exitCode!==null)throw Error(log)
    await new Promise(r=>setTimeout(r,50))
  }
  assert(log.includes('Simple KVM '+url),log)
  browser=await chromium.launch({executablePath:process.env.CHROME||'/usr/bin/google-chrome',headless:true})
  const page=await browser.newPage()
  page.setDefaultTimeout(10000)
  const errors=[]
  const controls=[], videoTraffic=[], replies=[]; let stall=false, withheld
  page.on('websocket',s=>{
    const video=new URL(s.url()).pathname==='/video'
    s.on('framesent',event=>{
      if(typeof event.payload==='string'){
        const frame=JSON.parse(event.payload)
        if(frame.type!=='hello')(video?videoTraffic:controls).push(frame)
      }
    })
    if(!video)s.on('framereceived',event=>{
      if(typeof event.payload==='string')replies.push(JSON.parse(event.payload))
    })
  })
  page.on('pageerror',e=>errors.push(e.message))
  page.on('console',msg=>{if(msg.type()==='error')errors.push(msg.text())})
  let onlyB=false, failFrame=false, listReplies=0
  if(!noVideo)await page.routeWebSocket('**/video',client=>{
    const server=client.connectToServer()
    server.onMessage(data=>{
      if(stall&&typeof data!=='string'){withheld=()=>client.send(data);return}
      let msg
      if(typeof data==='string')try{msg=JSON.parse(data)}catch{}
      if(failFrame&&(typeof data!=='string'||msg?.type==='videoWait')){
        failFrame=false
        client.send(JSON.stringify({type:'videoError',error:'模拟采集设备拔出'}))
        return
      }
      if(msg?.type==='videoSources'){
        listReplies++
        if(onlyB) data=JSON.stringify({...msg,sources:msg.sources.filter(src=>src.id==='mock-b'),selected:'mock-b'})
      }
      client.send(data)
    })
  })
  await page.goto(url)
  const screen = page.locator('.screen-container')
  assert.equal(await page.locator('.monitor-base,.brand-badge').count(),0)
  const desktop = await screen.boundingBox()
  const size = page.viewportSize()
  assert(desktop.height>=size.height-30, 'desktop video area leaves unused space')
  assert(desktop.width>=size.width*.74, 'desktop video area is too narrow')
  await page.setViewportSize({width:390,height:844})
  const mobile = await screen.boundingBox()
  const mobilePanel = await page.locator('.control-tower').boundingBox()
  assert(mobile.width>=360&&mobile.height>=200,'mobile video area is too small')
  assert(mobilePanel.y>=mobile.y+mobile.height,'mobile controls overlap the video')
  await page.setViewportSize(size)
  await page.getByLabel('访问令牌').fill(token)
  const toggle=page.locator('#ctrl-connection')
  await toggle.evaluate(el=>el.dataset.smokeMarker='same-button')
  await toggle.click()
  await page.getByRole('button',{name:'断开连接',exact:true}).waitFor()
  assert.equal(await toggle.getAttribute('data-smoke-marker'),'same-button')
  assert(await page.getByLabel('访问令牌').isDisabled())
  if(realVideo){
    const view=page.locator('canvas')
    await view.waitFor({timeout:12000})
    const dims=await view.evaluate(c=>[c.width,c.height])
    assert(dims[0]>0&&dims[1]>0)
    await page.getByRole('button',{name:'停止画面',exact:true}).click()
    await view.waitFor({state:'hidden'})
    await page.getByRole('button',{name:'启动画面',exact:true}).click()
    await view.waitFor({timeout:12000})
    await page.getByRole('button',{name:'断开连接',exact:true}).click()
    await page.getByLabel('访问令牌').waitFor()
    assert.deepEqual(errors,[])
    console.log('Chromium real UVC: MJPEG '+dims.join('x')+' / stop / restart / disconnect OK')
    return
  }
  await page.getByText(hardware?'J1 已连接':'模拟 · J1 已连接',{exact:true}).waitFor()
  const panel=page.getByRole('complementary',{name:'控制面板'})
  const checkPanel=()=>panel.evaluate(el=>{
    const r=el.getBoundingClientRect()
    const controls=[...el.querySelectorAll('button,select,input')].filter(x=>x.offsetWidth)
    return [el.scrollHeight-el.clientHeight,el.scrollWidth-el.clientWidth,
      controls.every(x=>{const b=x.getBoundingClientRect();return b.left>=r.left&&b.right<=r.right})]
  })
  await page.setViewportSize({width:1280,height:720})
  assert.deepEqual(await checkPanel(),[0,0,true],'connected sidebar should fit at 1280x720')
  await page.setViewportSize({width:1024,height:480})
  const tight=await checkPanel()
  assert(tight[0]>0&&tight[1]===0&&tight[2],'short sidebar should scroll vertically only')
  await page.getByRole('button',{name:'显示测试图',exact:true}).scrollIntoViewIfNeeded()
  assert(await page.getByRole('button',{name:'显示测试图',exact:true}).evaluate(btn=>
    btn.getBoundingClientRect().bottom<=btn.closest('aside').getBoundingClientRect().bottom))
  await page.setViewportSize(size)
  await panel.evaluate(el=>el.scrollTop=0)

  if(!noVideo){
    await page.getByLabel('视频输入设备').locator('option[value=mock-b]').waitFor({state:'attached'})
    const pixel = () => page.locator('canvas').evaluate(c=>{const d=c.getContext('2d').getImageData(320,180,1,1).data;return [d[0],d[1]]})
    const expectColor=async(color)=>{for (let n=0;n<60;n++){const [r,g]=await pixel();if(color==='green'?g-r>20:r-g>20)return;await page.waitForTimeout(60)}throw Error('wrong MJPEG source pixel: '+await pixel())}
    await page.locator('.video-viewport').waitFor()
    assert.deepEqual(await page.locator('.crt-content').evaluate(el=>{
      const css=getComputedStyle(el)
      return [css.animationName,css.opacity,css.filter]
    }),['none','1','none'])
    await expectColor('green')
    const resolution=page.getByLabel('采集分辨率')
    await resolution.selectOption('1920x1080')
    await page.waitForFunction(()=>document.querySelector('[aria-label="采集分辨率"]').value==='1920x1080')
    assert(videoTraffic.some(m=>m.type==='videoSelect'&&m.size==='1920x1080'))
    await expectColor('green')
    const calib=page.getByRole('button',{name:'屏幕校正',exact:true})
    const dimensions=(w,h)=>page.waitForFunction(([x,y])=>{
      const c=document.querySelector('canvas')
      return c.width===x&&c.height===y
    },[w,h])
    const beforeCrop=controls.length
    await calib.click()
    const surface=page.getByLabel('屏幕区域框选')
    const bounds=await surface.boundingBox()
    const drag=async(x,y,u,v)=>{
      await page.mouse.move(bounds.x+x*bounds.width,bounds.y+y*bounds.height)
      await page.mouse.down()
      await page.mouse.move(bounds.x+u*bounds.width,bounds.y+v*bounds.height,{steps:6})
      await page.mouse.up()
    }
    await drag(.25,.25,.75,.75)
    await page.getByLabel('4× 校正放大镜').waitFor()
    await page.waitForFunction(()=>{
      const c=document.querySelector('.crop-lens')
      if(!c)return false
      const [r,g,b]=c.getContext('2d').getImageData(64,64,1,1).data
      return r===72&&g===243&&b===160
    })
    await page.getByRole('button',{name:'右下角',exact:true}).click()
    await page.keyboard.press('ArrowRight')
    await page.keyboard.press('Shift+ArrowDown')
    await page.keyboard.press('ArrowUp')
    await page.keyboard.press('Enter')
    await dimensions(321,189)
    assert(!controls.slice(beforeCrop).some(m=>['mouse','mouseAbs','keyboard'].includes(m.type)),'crop edit leaked HID input')
    await calib.click()
    await dimensions(640,360)
    await page.keyboard.press('Escape')
    await dimensions(321,189)
    await page.getByLabel('视频输入设备').selectOption('mock-b')
    await dimensions(640,360)
    await page.getByLabel('视频输入设备').selectOption('mock-a')
    await dimensions(321,189)
    await calib.click()
    await page.getByRole('button',{name:'恢复原始',exact:true}).click()
    await dimensions(640,360)

    await page.getByLabel('视频输入设备').selectOption('mock-b')
    await expectColor('red')
    await page.getByRole('button',{name:'刷新设备',exact:true}).click()
    assert.equal(await page.getByLabel('视频输入设备').inputValue(),'mock-b')
    await page.getByLabel('视频输入设备').selectOption('mock-a')
    await expectColor('green')
    assert(await page.locator('canvas').evaluate(c=>c.width===640&&c.height===360))
    await page.getByRole('button',{name:'捕获键鼠',exact:true}).click()
    await page.getByRole('button',{name:'退出捕获',exact:true}).and(page.locator(':enabled')).waitFor()
    const beforeLoss=controls.length, beforeVideo=videoTraffic.length
    onlyB=true
    failFrame=true
    const refresh=page.getByRole('button',{name:'刷新设备',exact:true})
    await page.getByText('原采集设备已断开，请重新选择').waitFor()
    await page.getByRole('button',{name:'退出捕获',exact:true}).and(page.locator(':enabled')).waitFor({state:'hidden'})
    const beforeRefresh=listReplies
    await refresh.click()
    for(let i=0;i<20&&listReplies===beforeRefresh;i++)await page.waitForTimeout(50)
    assert(listReplies>beforeRefresh,'repeat refresh had no reply')
    assert.equal(await page.getByLabel('视频输入设备').inputValue(),'')
    assert(await page.locator('canvas').isHidden())
    const lossTraffic=controls.slice(beforeLoss)
    assert(lossTraffic.some(m=>m.type==='release'))
    assert(!videoTraffic.slice(beforeVideo).some(m=>m.type==='videoSelect'),'automatically switched after unplug')
    await page.getByLabel('视频输入设备').selectOption('mock-b')
    await expectColor('red')
    await page.getByRole('button',{name:'断开连接',exact:true}).click()
    await page.getByRole('button',{name:'连接',exact:true}).click()
    await page.getByText('模拟 · J1 已连接',{exact:true}).waitFor()
    await expectColor('red') // a sole device still starts on a fresh connection

  }
  if(hardware){
    if(process.env.KVM_EXPECT_HID==='absent'){
      await page.getByText('键鼠待验证',{exact:true}).waitFor()
      assert(await page.getByRole('button',{name:'捕获键鼠',exact:true}).isDisabled())
    }
    await page.getByRole('button',{name:'显示测试图',exact:true}).click()
    await page.getByText('测试图已送达，请检查屏幕四角').waitFor()
    await page.getByRole('button',{name:'断开连接',exact:true}).click()
    await page.getByLabel('访问令牌').waitFor()
    assert.deepEqual(errors,[])
    console.log('Chromium real CTRL: auto-discovery / OLED frame / disconnect OK')
    return
  }
  await page.getByRole('button',{name:'PC2',exact:true}).click()
  await page.locator('button[aria-pressed=true]').filter({hasText:'PC2'}).waitFor()
  await page.getByRole('button',{name:'断开',exact:true}).click()
  await page.locator('button[aria-pressed=true]').filter({hasText:'断开'}).waitFor()
  await page.getByRole('button',{name:'初始化',exact:true}).click()
  await page.getByText('已开启').waitFor()
  await page.getByRole('button',{name:'关屏',exact:true}).click()
  await page.getByText('已关闭').waitFor()
  await page.getByRole('button',{name:'显示测试图',exact:true}).click()
  await page.getByText('测试图已送达，请检查屏幕四角').waitFor()
  await page.getByRole('button',{name:/^快捷键/}).click()
  await page.getByRole('button',{name:'Ctrl + Alt + Del',exact:true}).click()
  await page.waitForTimeout(150)
  assert(controls.some(x=>x.type==='keyboard'&&x.modifiers===5&&x.keys[0]===0x4c))
  assert(controls.some(x=>x.type==='release'))
  const cursorPref=panel.getByLabel('显示本地光标')
  await cursorPref.uncheck()
  assert.equal(await page.evaluate(()=>localStorage.getItem('simple-kvm.local-cursor')),'false')
  await page.getByRole('button',{name:'捕获键鼠',exact:true}).click()
  await page.getByRole('button',{name:'退出捕获',exact:true}).and(page.locator(':enabled')).waitFor()
  assert(!controls.some(x=>['mouse','mouseAbs'].includes(x.type)&&x.buttons!==0),'capture click leaked')
  await page.keyboard.down('KeyA')
  await page.keyboard.up('KeyA')
  for(let i=0;i<30&&!controls.some(x=>x.type==='keyboard'&&x.keys[0]===4);i++)await page.waitForTimeout(25)
  assert(controls.some(x=>x.type==='keyboard'&&x.keys[0]===4))
  const exitCapture=page.getByRole('button',{name:'退出捕获',exact:true})
  const captureButton=page.getByRole('button',{name:'捕获键鼠',exact:true})
  const canvas=page.locator('canvas')
  const assertFocused=()=>screen.evaluate(el=>document.activeElement===el&&document.pointerLockElement===null)
  const waitTraffic=async(fn)=>{
    for(let i=0;i<50&&!fn();i++)await page.waitForTimeout(20)
    assert(fn())
  }
  const checkExit=async(showCursor)=>{
    await exitCapture.waitFor()
    assert(await assertFocused(),'capture must focus the screen without locking the mouse')
    assert.equal(await canvas.evaluate(el=>getComputedStyle(el).cursor),'none')
    assert.equal((await exitCapture.textContent()).trim(),'','exit control should only show an icon')
    assert.equal(await exitCapture.locator('svg').count(),1)
    const menu=await exitCapture.boundingBox()
    assert.equal(menu.width,28)
    assert.equal(menu.height,28)
    const videoBox=await canvas.boundingBox()
    const x=Math.floor(videoBox.x+videoBox.width*.25),y=Math.floor(videoBox.y+videoBox.height*.65)
    const xHid=Math.round((x-videoBox.x)/videoBox.width*32767),yHid=Math.round((y-videoBox.y)/videoBox.height*32767)
    const beforeMove=controls.length
    await canvas.evaluate((node,[clientX,clientY])=>node.dispatchEvent(new MouseEvent('mousemove',{
      bubbles:true,clientX,clientY,movementX:100000,movementY:-100000
    })),[x,y])
    await waitTraffic(()=>controls.slice(beforeMove).some(m=>m.type==='mouseAbs'&&m.x===xHid&&m.y===yHid))
    assert.equal(await page.locator('.kvm-virtual-cursor').isVisible(),showCursor)
    const beforeDragRelease=controls.length
    await page.mouse.move(x,y);await page.mouse.down()
    await waitTraffic(()=>controls.slice(beforeDragRelease).some(m=>m.type==='mouseAbs'&&m.buttons===1))
    const outside=await panel.boundingBox()
    const afterDown=controls.length
    await page.mouse.move(outside.x+5,outside.y+5)
    await page.waitForTimeout(120)
    assert(!controls.slice(afterDown).some(m=>m.type==='mouseAbs'),'movement outside the picture leaked')
    await page.mouse.up()
    await waitTraffic(()=>controls.slice(afterDown).some(m=>m.type==='mouseAbs'&&m.buttons===0&&m.x===xHid&&m.y===yHid))
    assert.equal(await exitCapture.evaluate(node=>getComputedStyle(node,'::after').visibility),'hidden')
    await page.mouse.move(menu.x+menu.width/2,menu.y+menu.height/2)
    assert.equal(await exitCapture.evaluate(node=>getComputedStyle(node,'::after').visibility),'visible')
    const beforeDrag=controls.length
    await page.mouse.down()
    await page.mouse.move(menu.x+menu.width/2-95,menu.y+menu.height/2-65)
    await page.locator('.virtual-drag').waitFor()
    await page.mouse.up()
    await page.locator('.virtual-drag').waitFor({state:'hidden'})
    const after=await exitCapture.boundingBox()
    assert(after.x<menu.x-70&&after.y<menu.y-40,'exit box did not follow drag')
    assert(await assertFocused(),'drag ended capture')
    assert(!controls.slice(beforeDrag).some(m=>['release','mouseAbs','mouse'].includes(m.type)),'drag leaked to remote')
    assert(await page.evaluate(()=>localStorage.getItem('simple-kvm.capture-exit')))
    await page.mouse.move(after.x+after.width/2,after.y+after.height/2)
    const beforeShift=controls.length
    await page.keyboard.down('ShiftLeft')
    await waitTraffic(()=>controls.slice(beforeShift).some(m=>m.type==='keyboard'&&m.modifiers===2))
    const before=controls.length
    await page.mouse.down()
    await page.mouse.up()
    await exitCapture.waitFor({state:'hidden'})
    await waitTraffic(()=>controls.slice(before).some(m=>m.type==='release'))
    await page.keyboard.up('ShiftLeft')
    await page.keyboard.press('KeyB')
    await page.waitForTimeout(120)
    assert.equal(controls.slice(before).filter(m=>m.type==='release').length,1)
    assert(!controls.slice(before).some(m=>['mouse','mouseAbs','keyboard'].includes(m.type)),'menu click leaked: '+JSON.stringify(controls.slice(before)))
  }
  if(!noVideo){
    stall=true
    await waitTraffic(()=>withheld)
    const before=controls.length, beforeReply=replies.length
    await page.keyboard.press('KeyC')
    await waitTraffic(()=>controls.slice(before).some(m=>m.type==='keyboard'&&m.keys[0]===6))
    await waitTraffic(()=>replies.slice(beforeReply).some(m=>m.action==='keyboard'&&m.state?.hidReady&&!m.error))
    stall=false;withheld()
  }
  await checkExit(false)
  await cursorPref.check()
  await captureButton.click()
  await exitCapture.waitFor()
  const marker=page.locator('.kvm-virtual-cursor')
  const cursorBox=await canvas.boundingBox()
  const pointerX=Math.floor(cursorBox.x+cursorBox.width*.42),pointerY=Math.floor(cursorBox.y+cursorBox.height*.54)
  await page.mouse.move(pointerX,pointerY)
  await marker.waitFor()
  const mb=await marker.boundingBox()
  assert(Math.abs(mb.x+mb.width/2-pointerX)<1&&Math.abs(mb.y+mb.height/2-pointerY)<1,'local marker differs from actual pointer')
  const outsideBox=await panel.boundingBox()
  await page.mouse.move(outsideBox.x+5,outsideBox.y+5)
  await marker.waitFor({state:'hidden'})
  await screen.evaluate(el=>el.blur())
  await exitCapture.waitFor({state:'hidden'})
  await page.setViewportSize({width:1280,height:840})
  await page.evaluate(()=>{document.cookie='simple-kvm-toolbar-v1='+encodeURIComponent(JSON.stringify({x:.8,y:0}))+'; Path=/'})
  await page.getByRole('button',{name:'全屏',exact:true}).click()
  await page.waitForFunction(()=>!!document.fullscreenElement)
  assert.deepEqual(await page.evaluate(()=>JSON.parse(localStorage.getItem('simple-kvm.fullscreen-position'))),{x:.8,y:0})
  assert(!await page.evaluate(()=>document.cookie.includes('simple-kvm-toolbar-v1=')))
  const standaloneExit=page.getByRole('button',{name:'退出全屏',exact:true})
  const fpsBadge=page.getByRole('button',{name:'展开全屏工具栏'})
  await fpsBadge.waitFor()
  assert.equal(await fpsBadge.getAttribute('aria-expanded'),'false')
  assert.equal(await standaloneExit.count(),0,'fullscreen opened with the toolbar expanded')
  await fpsBadge.click()
  await standaloneExit.waitFor()
  assert.equal(await page.getByText(/^[0-9.]+ FPS$/).count(),0,'expanded toolbar duplicated FPS')
  await page.getByRole('button',{name:'折叠全屏工具栏'}).click()
  await fpsBadge.waitFor()
  assert.match(await fpsBadge.innerText(),/^[0-9.]+ FPS$/)
  await page.waitForTimeout(350)
  await page.locator('canvas').click({position:{x:40,y:130}})
  assert(await fpsBadge.isVisible(),'collapsed FPS hidden by capture')
  assert(await assertFocused())
  assert.equal(await page.locator('.kvm-float-exit').count(),0,'fullscreen showed a separate capture exit')
  const beforeMenu=controls.length
  await fpsBadge.click()
  await standaloneExit.waitFor()
  await page.locator('.kvm-grabbed').waitFor({state:'hidden'})
  await waitTraffic(()=>controls.slice(beforeMenu).some(m=>m.type==='release'))
  assert(!controls.slice(beforeMenu).some(m=>m.type==='mouseAbs'&&m.buttons),'FPS click leaked to remote')
  assert(await page.evaluate(()=>!!document.fullscreenElement),'FPS click closed fullscreen')
  await page.getByRole('button',{name:'折叠全屏工具栏'}).click()
  await page.waitForTimeout(400)
  await page.locator('canvas').click({position:{x:40,y:130}})
  assert(await assertFocused())
  const hidBeforeEscape=controls.length
  await page.evaluate(()=>document.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape',code:'Escape',bubbles:true,cancelable:true})))
  await page.locator('.kvm-grabbed').waitFor({state:'hidden'})
  assert(await page.evaluate(()=>!!document.fullscreenElement),'releasing capture closed fullscreen')
  assert(!controls.slice(hidBeforeEscape).some(m=>m.type==='keyboard'&&m.keys?.includes(0x29)),'Escape was sent to remote HID')
  await fpsBadge.click()
  assert.equal(await page.getByText(/^[0-9.]+ FPS$/).count(),0,'re-expanded toolbar duplicated FPS')
  await standaloneExit.click()
  await page.waitForFunction(()=>!document.fullscreenElement)
  await page.getByRole('button',{name:'全屏',exact:true}).click()
  await page.waitForFunction(()=>!!document.fullscreenElement)
  await fpsBadge.waitFor()
  assert.equal(await standaloneExit.count(),0,'fullscreen re-entry retained the expanded toolbar')
  await page.keyboard.press('Escape')
  await page.waitForFunction(()=>!document.fullscreenElement)
  assert(!controls.some(f=>f.type.startsWith('video')),'video used control socket')
  assert(!videoTraffic.some(f=>!f.type.startsWith('video')),'HID used video socket')
  await page.getByRole('button',{name:'断开连接',exact:true}).click()
  await page.getByRole('button',{name:'连接',exact:true}).waitFor()
  assert.equal(await toggle.getAttribute('data-smoke-marker'),'same-button')
  assert(await page.getByLabel('访问令牌').isEnabled())
  assert.equal(await page.getByLabel('访问令牌').inputValue(),token)
  if(!noVideo){
    // Reconnect with both inputs attached; the saved choice must win over server default A.
    onlyB=false
    await toggle.click()
    await page.getByRole('button',{name:'断开连接',exact:true}).waitFor()
    const source=page.getByLabel('视频输入设备')
    const resolution=page.getByLabel('采集分辨率')
    await page.waitForFunction(()=>document.querySelector('#video-source').value==='mock-b')
    await resolution.selectOption('1280x720')
    await page.waitForFunction(()=>document.querySelector('[aria-label="采集分辨率"]').value==='1280x720')
    await page.getByRole('checkbox',{name:'填满',exact:true}).check()
    await cursorPref.uncheck()
    const wheel=page.getByRole('slider',{name:'滚轮灵敏度'})
    await wheel.focus()
    await wheel.press('End')
    assert.equal(await wheel.inputValue(),'300')
    await page.reload()
    assert.equal(await page.getByLabel('访问令牌').inputValue(),'')
    await page.getByRole('button',{name:'连接',exact:true}).waitFor()
    assert.equal(await wheel.inputValue(),'300')
    assert(!await cursorPref.isChecked())
    assert.deepEqual(await page.evaluate(()=>JSON.parse(localStorage.getItem('simple-kvm.fullscreen-position'))),{x:.8,y:0})
    const beforeRestore=videoTraffic.length
    await page.getByLabel('访问令牌').fill(token)
    await toggle.click()
    await page.waitForFunction(()=>document.querySelector('#video-source')?.value==='mock-b' &&
      document.querySelector('[aria-label="采集分辨率"]')?.value==='1280x720')
    assert.equal(await source.inputValue(),'mock-b')
    assert.equal(await resolution.inputValue(),'1280x720')
    assert(await page.getByRole('checkbox',{name:'填满',exact:true}).isChecked())
    assert(videoTraffic.slice(beforeRestore).some(m=>m.type==='videoSelect'&&m.Source==='mock-b'&&m.size==='1280x720'))
    await page.getByRole('button',{name:'断开连接',exact:true}).click()
  }
  assert.deepEqual(errors,[])
  console.log('Chromium: token / PC2 / disconnect / OLED / shortcut / bounded absolute pointer / cursor switch / draggable exit / fullscreen FPS / isolated video + HID OK' + (noVideo?' (video not tested)':' / MJPEG 640x360'))
}
test().catch(e=>{console.error(e,log);process.exitCode=1}).finally(async()=>{
  await browser?.close()
  child.kill()
  rmSync(dir,{recursive:true,force:true})
})
