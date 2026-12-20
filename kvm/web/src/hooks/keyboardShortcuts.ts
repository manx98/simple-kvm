export interface Shortcut {
  label: string;
  description: string;
  codes: readonly string[];
}
export const SHORTCUT_GROUPS: { label: string; shortcuts: Shortcut[] }[] = [
  { label: '系统组合键', shortcuts: [
    {label:'Ctrl + Alt + Del',description:'安全选项 / 登录',codes:['ControlLeft','AltLeft','Delete']},
    {label:'Ctrl + Shift + Esc',description:'Windows 任务管理器',codes:['ControlLeft','ShiftLeft','Escape']},
    {label:'Alt + Tab',description:'切换窗口',codes:['AltLeft','Tab']},
    {label:'Alt + F4',description:'关闭当前窗口',codes:['AltLeft','F4']},
    {label:'Win',description:'开始菜单 / Super',codes:['MetaLeft']},
    {label:'Win + R',description:'运行',codes:['MetaLeft','KeyR']},
    {label:'Win + E',description:'文件资源管理器',codes:['MetaLeft','KeyE']},
    {label:'Win + D',description:'显示桌面',codes:['MetaLeft','KeyD']},
    {label:'Win + L',description:'锁定远端 Windows',codes:['MetaLeft','KeyL']},
    {label:'Win + Tab',description:'任务视图',codes:['MetaLeft','Tab']},
    {label:'Ctrl + Alt + T',description:'Linux 终端（视桌面环境而定）',codes:['ControlLeft','AltLeft','KeyT']},
    {label:'Ctrl + Alt + F1',description:'Linux 虚拟终端 1',codes:['ControlLeft','AltLeft','F1']},
    {label:'Ctrl + Alt + F2',description:'Linux 虚拟终端 2',codes:['ControlLeft','AltLeft','F2']},
  ]},
  {label:'功能键',shortcuts:Array.from({length:12},(_,i)=>({label:'F'+(i+1),description:'发送 F'+(i+1),codes:['F'+(i+1)]}))},
  {label:'特殊键',shortcuts:[
    {label:'Esc',description:'退出 / 取消',codes:['Escape']},
    {label:'Tab',description:'切换焦点',codes:['Tab']},
    {label:'Del',description:'删除',codes:['Delete']},
    {label:'Insert',description:'插入',codes:['Insert']},
    {label:'Home',description:'起始位置',codes:['Home']},
    {label:'End',description:'结束位置',codes:['End']},
    {label:'PgUp',description:'上一页',codes:['PageUp']},
    {label:'PgDn',description:'下一页',codes:['PageDown']},
    {label:'PrtSc',description:'截屏',codes:['PrintScreen']},
    {label:'Pause',description:'Pause / Break',codes:['Pause']},
    {label:'Menu',description:'上下文菜单',codes:['ContextMenu']},
  ]},
];

const modifierCodes = {
  ctrl:'ControlLeft', alt:'AltLeft', shift:'ShiftLeft', meta:'MetaLeft',
} as const;

// The backend expects modifier flags to represent the complete current
// state on every event. Release in reverse order; never append a generic
// release after the chord (the backend would discard queued key reports).
export function shortcutReports(codes: readonly string[]) {
  const held = new Set<string>();
  const reports = [];
  const report = (code:string,event:'keydown'|'keyup') => {
    if(event==='keydown') held.add(code);
    else held.delete(code);
    return {type:'keyboard',event,code,key:code,modifiers:{
      ctrl:held.has(modifierCodes.ctrl),alt:held.has(modifierCodes.alt),
      shift:held.has(modifierCodes.shift),meta:held.has(modifierCodes.meta),
    }};
  };
  for(const code of codes) reports.push(report(code,'keydown'));
  for(const code of [...codes].reverse()) reports.push(report(code,'keyup'));
  return reports;
}
