// Own exactly the KVM fullscreen element. Browser-driven exits (Esc,
// switching tabs, OS gestures) are authoritative, including asynchronous
// fullscreenchange events. Never exit another component's fullscreen.
export function createNativeFullscreen(
  doc: Document,
  element: HTMLElement,
  onChange: (active: boolean) => void,
  onError: (message: string) => void,
) {
  let desired = false;
  let entering = false;
  let leaving = false;
  let active = false;
  let disposed = false;
  const ownsFullscreen = () => doc.fullscreenElement === element;

  function sync() {
    const next = ownsFullscreen();
    // A disconnect can race with the browser granting an entry request.
    // Do not reactivate remote input while cancelling that late entry.
    if (next && !desired && !active) {
      if (!leaving) void exit();
      return;
    }
    if (next !== active) {
      active = next;
      if (!disposed) onChange(next);
    }
    if (!next && !entering) desired = false;
  }

  async function enter() {
    if (disposed || entering || leaving || ownsFullscreen()) return;
    if (!doc.fullscreenEnabled || typeof element.requestFullscreen !== 'function') {
      onError('当前浏览器或页面不允许原生全屏');
      return;
    }
    if (doc.fullscreenElement) {
      onError('请先退出其他元素的全屏模式');
      return;
    }
    desired = true;
    entering = true;
    try {
      // Invoke synchronously inside the button's user-activation handler.
      await element.requestFullscreen();
    } catch (error) {
      desired = false;
      if (!disposed) onError('进入全屏失败：' + String(error));
    } finally {
      entering = false;
      sync();
    }
  }

  async function exit() {
    desired = false;
    if (!ownsFullscreen() || leaving) return;
    leaving = true;
    try {
      await doc.exitFullscreen();
    } catch (error) {
      // Retain the actual browser state on failure; do not loop exit calls.
      desired = ownsFullscreen();
      if (!disposed) onError('退出全屏失败：' + String(error));
    } finally {
      leaving = false;
      sync();
    }
  }

  doc.addEventListener('fullscreenchange', sync);
  return {
    enter,
    exit,
    dispose() {
      disposed = true;
      doc.removeEventListener('fullscreenchange', sync);
      void exit();
    },
  };
}
