import { useEffect, useLayoutEffect, useRef, useState } from 'react';
import type { ReactNode, PointerEvent as ReactPointerEvent } from 'react';
import { readSettingsCookie, writeSettingsCookie } from './hooks/browserSettings';
import { DEFAULT_TOOLBAR_POSITION, validToolbarPosition, toolbarPixels, toolbarFraction, toolbarDragMoved, type ToolbarPosition } from './hooks/toolbarPosition';

const COOKIE='simple-kvm-toolbar-v1';
function loadPosition():ToolbarPosition {
  const saved=readSettingsCookie(COOKIE);
  return validToolbarPosition(saved)?saved:DEFAULT_TOOLBAR_POSITION;
}

export function FullscreenToolbar({children,fps,onDragStart,onSaveFailure}:{
  children:ReactNode;
  fps:number;
  onDragStart:()=>void;
  onSaveFailure:()=>void;
}) {
  const root=useRef<HTMLDivElement>(null);
  const [initialPosition]=useState(loadPosition);
  const position=useRef<ToolbarPosition>(initialPosition);
  const drag=useRef<{id:number;dx:number;dy:number;startX:number;startY:number;moved:boolean;previous:ToolbarPosition}|null>(null);
  const suppressClick=useRef(false);
  const [dragging,setDragging]=useState(false);
  const [collapsed,setCollapsed]=useState(false);
  const space=()=>{
    const el=root.current;
    if(!el)return null;
    return {width:window.innerWidth,height:window.innerHeight,toolbarWidth:el.offsetWidth,toolbarHeight:el.offsetHeight};
  };
  const layout=()=>{
    const s=space(),el=root.current;
    if(!s||!el)return;
    const p=toolbarPixels(position.current,s);
    el.style.left=p.x+'px';
    el.style.top=p.y+'px';
    el.style.right='auto';
  };
  useLayoutEffect(()=>{
    layout();
    const observer=new ResizeObserver(layout);
    if(root.current)observer.observe(root.current);
    window.addEventListener('resize',layout);
    return ()=>{observer.disconnect();window.removeEventListener('resize',layout);};
  },[]);
  const save=()=>{
    if(!writeSettingsCookie(COOKIE,position.current))onSaveFailure();
  };
  const start=(e:ReactPointerEvent<HTMLButtonElement>)=>{
    if(e.button!==0||!e.isPrimary||drag.current||!root.current)return;
    e.preventDefault();
    const rect=root.current.getBoundingClientRect();
    onDragStart();
    suppressClick.current=false;
    drag.current={id:e.pointerId,dx:e.clientX-rect.left,dy:e.clientY-rect.top,startX:e.clientX,startY:e.clientY,moved:false,previous:position.current};
    // Window listeners also cover browsers which do not grant capture.
    try { e.currentTarget.setPointerCapture(e.pointerId); } catch { /* use window fallback */ }
  };
  const saveFailureRef=useRef(onSaveFailure);
  useLayoutEffect(()=>{saveFailureRef.current=onSaveFailure;},[onSaveFailure]);
  useEffect(()=>{
    const move=(e:PointerEvent)=>{
      const d=drag.current,s=space();
      if(!d||d.id!==e.pointerId||!s)return;
      e.preventDefault();
      if(!d.moved){
        if(!toolbarDragMoved(e.clientX-d.startX,e.clientY-d.startY))return;
        d.moved=true;
        suppressClick.current=true;
        setDragging(true);
      }
      position.current=toolbarFraction(e.clientX-d.dx,e.clientY-d.dy,s);
      layout();
    };
    const finish=(e:PointerEvent)=>{
      const d=drag.current;
      if(!d||d.id!==e.pointerId)return;
      move(e);
      drag.current=null;
      setDragging(false);
      if(d.moved&&!writeSettingsCookie(COOKIE,position.current))saveFailureRef.current();
    };
    const cancel=()=>{
      if(!drag.current)return;
      position.current=drag.current.previous;
      suppressClick.current=true;
      drag.current=null;
      setDragging(false);
      layout();
    };
    const cancelPointer=(e:PointerEvent)=>{if(drag.current?.id===e.pointerId)cancel();};
    window.addEventListener('pointermove',move,true);
    window.addEventListener('pointerup',finish,true);
    window.addEventListener('pointercancel',cancelPointer,true);
    window.addEventListener('blur',cancel);
    return ()=>{
      window.removeEventListener('pointermove',move,true);
      window.removeEventListener('pointerup',finish,true);
      window.removeEventListener('pointercancel',cancelPointer,true);
      window.removeEventListener('blur',cancel);
    };
  },[]);
  return <div ref={root} className={`fullscreen-toolbar ${dragging?'toolbar-dragging':''} ${collapsed?'toolbar-collapsed':''}`}>
    {!collapsed&&<button type="button" className="toolbar-drag-handle" aria-label="拖动全屏工具栏" title="拖动工具栏 · 双击恢复右上角"
      onPointerDown={start}
      onDoubleClick={()=>{position.current=DEFAULT_TOOLBAR_POSITION;layout();save();}}>
      <svg width="18" height="22" viewBox="0 0 18 22" fill="currentColor" aria-hidden="true">
        {[5,11,17].map(y=><g key={y}><circle cx="6" cy={y} r="1.6"/><circle cx="12" cy={y} r="1.6"/></g>)}
      </svg>
    </button>}
    <button type="button" className={collapsed?'toolbar-fps-badge':'fullscreen-exit-btn toolbar-collapse-toggle'}
      aria-expanded={!collapsed} aria-label={collapsed?'展开全屏工具栏':'折叠全屏工具栏'}
      title={collapsed?'点击展开工具栏 · 拖动调整位置':'折叠工具栏'}
      onPointerDown={collapsed?start:undefined}
      onClick={e=>{
        if(collapsed&&e.detail!==0&&suppressClick.current)return;
        onDragStart();setCollapsed(v=>!v);
      }}>
      {collapsed?`${fps.toFixed(1)} FPS`:<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
        <path d="m15 5-7 7 7 7"/>
      </svg>}
    </button>
    {!collapsed&&children}
  </div>;
}
