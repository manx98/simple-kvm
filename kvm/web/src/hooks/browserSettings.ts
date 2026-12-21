export function readSetting(name:string): unknown {
  try {return JSON.parse(localStorage.getItem(name) ?? 'null');} catch {return null;}
}

export function writeSetting(name:string,value:unknown):boolean {
  try {localStorage.setItem(name,JSON.stringify(value));return true;} catch {return false;}
}

export function readSettingsCookie(name:string):unknown {
  try {
    const match=document.cookie.split('; ').find(s=>s.startsWith(name+'='));
    return match?JSON.parse(decodeURIComponent(match.slice(name.length+1))):null;
  } catch {return null;}
}

export function clearSettingsCookie(name:string):void {
  try {document.cookie=name+'=; Path=/; Max-Age=0; SameSite=Strict'+(location.protocol==='https:'?'; Secure':'');}catch{}
}
