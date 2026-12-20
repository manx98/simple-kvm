export function readSettingsCookie(name:string): unknown {
  const match=document.cookie.split('; ').find(s=>s.startsWith(name+'='));
  if(!match)return null;
  try {return JSON.parse(decodeURIComponent(match.slice(name.length+1)));} catch {return null;}
}
export function writeSettingsCookie(name:string,value:unknown):boolean {
  try {
    const payload=encodeURIComponent(JSON.stringify(value));
    document.cookie=name+'='+payload+'; Path=/; Max-Age=31536000; SameSite=Strict'+(location.protocol==='https:'?'; Secure':'');
    return document.cookie.split('; ').includes(name+'='+payload);
  }catch{return false;}
}
