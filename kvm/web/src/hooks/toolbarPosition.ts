export interface ToolbarPosition { x: number; y: number }
export interface ToolbarSpace { width: number; height: number; toolbarWidth: number; toolbarHeight: number }
export const DEFAULT_TOOLBAR_POSITION: ToolbarPosition = {x:1,y:0};
export const TOOLBAR_MARGIN = 12;
export const TOOLBAR_DRAG_THRESHOLD = 5;
export function toolbarDragMoved(dx:number,dy:number) {
  return Math.hypot(dx,dy)>=TOOLBAR_DRAG_THRESHOLD;
}
const clamp = (value:number) => Math.max(0,Math.min(1,value));

export function validToolbarPosition(value:unknown): value is ToolbarPosition {
  if(!value || typeof value!=='object') return false;
  const p=value as ToolbarPosition;
  return Number.isFinite(p.x)&&Number.isFinite(p.y)&&p.x>=0&&p.x<=1&&p.y>=0&&p.y<=1;
}

function travel(space:ToolbarSpace) {
  const mx=Math.min(TOOLBAR_MARGIN,Math.max(0,(space.width-space.toolbarWidth)/2));
  const my=Math.min(TOOLBAR_MARGIN,Math.max(0,(space.height-space.toolbarHeight)/2));
  return {mx,my,x:Math.max(0,space.width-space.toolbarWidth-2*mx),
    y:Math.max(0,space.height-space.toolbarHeight-2*my)};
}

export function toolbarPixels(position:ToolbarPosition,space:ToolbarSpace) {
  const t=travel(space);
  return {x:t.mx+clamp(position.x)*t.x,y:t.my+clamp(position.y)*t.y};
}

export function toolbarFraction(x:number,y:number,space:ToolbarSpace):ToolbarPosition {
  const t=travel(space);
  return {x:t.x?clamp((x-t.mx)/t.x):0,y:t.y?clamp((y-t.my)/t.y):0};
}

// The shortcut panel opens on the side with more vertical space and is
// horizontally clamped independently of the freely movable toolbar.
export function shortcutPopup(anchor:{left:number;right:number;top:number;bottom:number},width:number,height:number) {
  const margin=8,gap=8;
  const popupWidth=Math.min(340,Math.max(0,width-2*margin));
  const below=Math.max(0,height-anchor.bottom-gap-margin);
  const above=Math.max(0,anchor.top-gap-margin);
  const up=above>below && below<Math.min(580,height*.75);
  const maxHeight=Math.min(580,height*.75,up?above:below);
  return {left:Math.max(margin,Math.min(anchor.right-popupWidth,width-margin-popupWidth)),
    width:popupWidth,maxHeight,top:up?undefined:anchor.bottom+gap,
    bottom:up?height-anchor.top+gap:undefined};
}
