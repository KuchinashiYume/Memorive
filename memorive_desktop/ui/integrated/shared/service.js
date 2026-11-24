/* The one way the page's scripts call the desktop service. Memorive.service.call(method, params) sends
   window.pywebview.api.call(method, params) to ProductApi.call (memorive/desktop/api/product_api.py) and returns
   its answer as a promise. While a route waits for its first list, Memorive.decorations.trackCall (shared/decorations.js)
   shows the route's loading placeholder. Before pywebview is ready the promise is rejected with
   DESKTOP_SERVICE_NOT_CONNECTED; scripts that call at start wait for the pywebviewready event.
   Every route bridge and settings script calls through this; a bridge adds only what is its own (a receipt event,
   a request number).
   hold(group): from now on only the methods that begin so are sent. The answers to the others never come: while the
   data is moved the service answers nothing else, and the window opens anew when that is over (held(): whether so). */
(() => {
  'use strict';
  let only = null;
  const call = async (method, params = {}) => {
    if (only && !method.startsWith(only)) return new Promise(() => {});
    const api = window.pywebview?.api;
    if (typeof api?.call !== 'function') throw new Error('DESKTOP_SERVICE_NOT_CONNECTED');
    const send = () => api.call(method, params);
    return Memorive.decorations ? Memorive.decorations.trackCall(method, send) : send();
  };
  Memorive.service = Object.freeze({ call, hold: (group) => { only = group; }, held: () => only !== null });
})();
