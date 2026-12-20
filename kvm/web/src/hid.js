const ordered = (start, names) => Object.fromEntries(names.map((key,i)=>[key,start+i]))
export const usage = {
  ...ordered(4,[...'ABCDEFGHIJKLMNOPQRSTUVWXYZ'].map(s=>'Key'+s)),
  ...ordered(0x1e,[...'1234567890'].map(s=>'Digit'+s)),
  ...ordered(0x28,['Enter','Escape','Backspace','Tab','Space','Minus','Equal','BracketLeft','BracketRight','Backslash','IntlHash','Semicolon','Quote','Backquote','Comma','Period','Slash','CapsLock']),
  ...ordered(0x3a,Array.from({length:12},(_,i)=>'F'+(i+1))),
  ...ordered(0x46,['PrintScreen','ScrollLock','Pause','Insert','Home','PageUp','Delete','End','PageDown','ArrowRight','ArrowLeft','ArrowDown','ArrowUp','NumLock','NumpadDivide','NumpadMultiply','NumpadSubtract','NumpadAdd','NumpadEnter','Numpad1','Numpad2','Numpad3','Numpad4','Numpad5','Numpad6','Numpad7','Numpad8','Numpad9','Numpad0','NumpadDecimal','IntlBackslash','ContextMenu']),
}
const modifiers = ['ControlLeft','ShiftLeft','AltLeft','MetaLeft','ControlRight','ShiftRight','AltRight','MetaRight']
export function supports(code){ return modifiers.includes(code)||Object.hasOwn(usage,code) }
export function keyReport(codes){
  let keys=[],mask=0
  for(const code of codes){
    const idx=modifiers.indexOf(code)
    if(idx>=0) mask|=1<<idx
    else if(Object.hasOwn(usage,code) && !keys.includes(usage[code])) keys.push(usage[code])
  }
  return {keys:keys.length<=6?keys:[],modifiers:mask}
}
export const clamp = x=>Math.max(-127,Math.min(127,Math.trunc(x)))
export const routeName = x=>x===1?'PC1':x===2?'PC2':x===0?'断开':'未知'
