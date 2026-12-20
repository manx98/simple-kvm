// Linux desktop startup smoke test, without opening a real desktop tab.
const {chromium}=require(process.env.PLAYWRIGHT_ROOT||'playwright-core')
const {spawn}=require('node:child_process')
const {once}=require('node:events')
const {mkdtempSync,mkdirSync,writeFileSync,readFileSync,rmSync,existsSync}=require('node:fs')
const {tmpdir}=require('node:os')
const {join}=require('node:path')
const assert=require('node:assert/strict')
const dir=mkdtempSync(join(tmpdir(),'simple-kvm-launch-'))
const token='local-automated-test-not-a-real-token'
const path=join(dir,'opened-url')
const opener=join(dir,'test-browser')
const tokenFile=join(dir,'token')
mkdirSync(join(dir,'applications'))
mkdirSync(join(dir,'empty'))
writeFileSync(tokenFile,token,{mode:0o600})
writeFileSync(opener,'#!/bin/sh\nprintf "%s" "$1" > "$KVM_OPENED_URL"\n',{mode:0o700})
writeFileSync(join(dir,'applications','kvm-probe.desktop'),
 '[Desktop Entry]\nName=KVM Test Browser\nType=Application\nExec='+opener+' %u\nMimeType=x-scheme-handler/http;\n')
writeFileSync(join(dir,'mimeapps.list'),'[Default Applications]\nx-scheme-handler/http=kvm-probe.desktop;\n')
const env={...process.env,DISPLAY:':999',DE:'generic',BROWSER:opener,KVM_OPENED_URL:path,
 XDG_CONFIG_HOME:dir,XDG_CONFIG_DIRS:join(dir,'empty'),XDG_DATA_HOME:dir,XDG_DATA_DIRS:join(dir,'empty')}
delete env.XDG_CURRENT_DESKTOP
delete env.DESKTOP_SESSION
const pyz=process.env.KVM_PYZ
assert(pyz,'Set KVM_PYZ to the Python client package; see kvm/README.md')
const compact=process.env.KVM_COMPACT==='1'
const child=spawn(process.env.PYTHON||'python3',
 [pyz,'--mock','--listen','127.0.0.1:0','--token-file',tokenFile],
 {env,stdio:['ignore','ignore','pipe']})
const exited=once(child,'exit')
let log='',browser
child.stderr.on('data',s=>log+=s)
async function test(){
 for(let i=0;i<100&&(!existsSync(path)||!readFileSync(path,'utf8'));i++)await new Promise(r=>setTimeout(r,50))
 assert(existsSync(path),log)
 const url=readFileSync(path,'utf8')
 assert.match(url,/#launch=[a-f0-9]{48}$/)
 assert(!url.includes(token)&&!log.includes(url.split('#')[1]))
 browser=await chromium.launch({executablePath:process.env.CHROME||'/usr/bin/google-chrome',headless:true})
 const page=await browser.newPage()
 await page.goto(url)
 const input=page.getByLabel('访问令牌')
 await page.waitForFunction(()=>document.getElementById('token')?.value.length>0)
 assert.equal(await input.inputValue(),token)
 assert.equal(new URL(page.url()).hash,'')
 const replay=await browser.newPage()
 const rejected=replay.waitForResponse(r=>new URL(r.url()).pathname==='/_local/launch-token')
 await replay.goto(url)
 assert.equal((await rejected).status(),401)
 await replay.waitForFunction(()=>location.hash==='')
 assert.equal(await replay.getByLabel('访问令牌').inputValue(),'')
 const button=page.locator(compact?'#connect':'#ctrl-connection')
 await button.evaluate(el=>el.dataset.smokeMarker='same-button')
 await button.click()
 await page.getByRole('button',{name:'断开连接',exact:true}).waitFor()
 assert.equal(await button.getAttribute('data-smoke-marker'),'same-button')
 await page.getByText(compact?'J1 已连接 · 键鼠已应答':'模拟 · J1 已连接',{exact:true}).waitFor()
 if(compact){
  const canvas=page.locator('canvas')
  await canvas.waitFor()
  assert.deepEqual(await canvas.evaluate(c=>[c.width,c.height]),[640,360])
  await page.getByLabel('视频输入设备').selectOption('mock-b')
  await page.waitForFunction(()=>{
   const c=document.querySelector('canvas')
   const [r,g]=c.getContext('2d').getImageData(320,180,1,1).data
   return !c.hidden&&r-g>20
  })
  await page.getByRole('button',{name:'捕获键鼠',exact:true}).click()
  await page.waitForFunction(()=>document.pointerLockElement?.id==='video')
  await page.keyboard.press('KeyA')
  await page.evaluate(()=>document.exitPointerLock())
  await page.waitForFunction(()=>!document.pointerLockElement)
  await page.getByRole('button',{name:'PC2',exact:true}).click()
  await page.waitForFunction(()=>document.querySelector('[data-route="2"]').getAttribute('aria-pressed')==='true')
  await page.getByRole('button',{name:'四角测试图',exact:true}).click()
  await page.getByText('OLED 测试图已送达').waitFor()
 }
 await page.getByRole('button',{name:'断开连接',exact:true}).click()
 await page.getByRole('button',{name:'连接',exact:true}).waitFor()
 assert.equal(await button.getAttribute('data-smoke-marker'),'same-button')
 assert(await input.isEnabled())
 console.log('Chromium: desktop launch autofills, clears URL, rejects replay, requires Connect')
}
test().catch(e=>{console.error(e,log);process.exitCode=1}).finally(async()=>{
 await browser?.close()
 if(child.exitCode===null)child.kill('SIGTERM')
 await exited
 rmSync(dir,{recursive:true,force:true})
})
