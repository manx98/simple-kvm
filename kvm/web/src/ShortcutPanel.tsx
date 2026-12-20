import { useEffect, useLayoutEffect, useRef, useState } from 'react';
import { SHORTCUT_GROUPS, type Shortcut } from './hooks/keyboardShortcuts';
import { shortcutPopup } from './hooks/toolbarPosition';

export function ShortcutPanel({ disabled, fullscreen, onSend, onRelease }: {
  disabled:boolean;
  fullscreen?:boolean;
  onSend:(shortcut:Shortcut)=>void;
  onRelease:()=>void;
}) {
  const [open,setOpen]=useState(false);
  const root=useRef<HTMLDivElement>(null);
  const panel=useRef<HTMLDivElement>(null);
  useLayoutEffect(()=>{
    if(!fullscreen||!open)return;
    const layout=()=>{
      const anchor=root.current?.getBoundingClientRect(),el=panel.current;
      if(!anchor||!el)return;
      const p=shortcutPopup(anchor,window.innerWidth,window.innerHeight);
      Object.assign(el.style,{position:'fixed',left:p.left+'px',right:'auto',
        width:p.width+'px',maxHeight:p.maxHeight+'px',
        top:p.top===undefined?'auto':p.top+'px',bottom:p.bottom===undefined?'auto':p.bottom+'px',marginTop:'0'});
    };
    layout();
    let frame=0;
    const schedule=()=>{cancelAnimationFrame(frame);frame=requestAnimationFrame(layout);};
    const observer=new ResizeObserver(schedule);
    const toolbar=root.current?.closest('.fullscreen-toolbar');
    if(toolbar)observer.observe(toolbar);
    window.addEventListener('resize',schedule);
    return ()=>{observer.disconnect();cancelAnimationFrame(frame);window.removeEventListener('resize',schedule);};
  },[fullscreen,open]);
  useEffect(()=>{if(disabled)setOpen(false);},[disabled]);
  useEffect(()=>{
    if(!open)return;
    const outside=(event:PointerEvent)=>{
      if(!root.current?.contains(event.target as Node))setOpen(false);
    };
    const escape=(event:KeyboardEvent)=>{
      if(event.key==='Escape' && root.current?.contains(document.activeElement)){
        event.preventDefault();
        event.stopPropagation();
        setOpen(false);
        root.current?.querySelector('button')?.focus();
      }
    };
    document.addEventListener('pointerdown',outside,true);
    document.addEventListener('keydown',escape,true);
    return ()=>{
      document.removeEventListener('pointerdown',outside,true);
      document.removeEventListener('keydown',escape,true);
    };
  },[open]);
  return <div ref={root} className={`shortcut-root ${fullscreen?'shortcut-fullscreen':''}`}>
    <button type="button" className={fullscreen?'fullscreen-exit-btn':'retro-btn shortcut-toggle'}
      disabled={disabled} aria-expanded={open} onClick={()=>setOpen(v=>!v)}>快捷键 {open?'▴':'▾'}</button>
    {open&&!disabled&&<div ref={panel} className="shortcut-panel" aria-label="远端特殊快捷键">
      <div className="shortcut-heading">发送到远端设备</div>
      {SHORTCUT_GROUPS.map(group=><div key={group.label} className="shortcut-group">
        <div className="shortcut-group-label">{group.label}</div>
        <div className={`shortcut-grid ${group.label==='系统组合键'?'shortcut-combos':''}`}>
          {group.shortcuts.map(shortcut=><button type="button" key={shortcut.label}
            className="shortcut-key" title={shortcut.description}
            onClick={()=>{setOpen(false);onSend(shortcut);}}>{shortcut.label}</button>)}
        </div>
      </div>)}
      <button type="button" className="shortcut-key shortcut-release" onClick={()=>{setOpen(false);onRelease();}}>释放全部按键</button>
    </div>}
  </div>;
}
