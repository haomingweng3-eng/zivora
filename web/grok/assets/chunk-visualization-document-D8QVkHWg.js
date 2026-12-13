!function(t){try{var e="undefined"!=typeof window?window:"undefined"!=typeof global?global:"undefined"!=typeof globalThis?globalThis:"undefined"!=typeof self?self:{},n="Error\n    at "+t+":1:1";e._sentryDebugIds=e._sentryDebugIds||{},e._sentryDebugIds[n]="49a03002-e86f-4639-8da2-f1ef3ab7680e",e._sentryDebugIdIdentifier="sentry-dbid-49a03002-e86f-4639-8da2-f1ef3ab7680e"}catch(e){}}(import.meta.url);
import{r as e}from"./chunk-rolldown-runtime-BCiCTKAo.js";import{cc as t,hc as n,lc as r,sc as i,xL as a}from"./index.eager-platform-CHgfojr3.js";import{Gy as o,Kx as s,iy as ee,ln as c,mt as l,qy as u}from"./index.eager-common-DkzlrObW.js";var d=`visualization-escape`;function f(e){return`(function () {
  const apply = Reflect.apply;
  const descriptor = Object.getOwnPropertyDescriptor;
  const none = [];
  const replace = (holder, name, value) => Object.defineProperty(holder, name, { __proto__: null, value: value });
  const post = window.parent.postMessage.bind(window.parent);
  const nested = "iframe, frame, object, embed, fencedframe, portal";

  // Window capture listeners run in the order they were added, so this one runs before any fragment listener can stop Escape (https://dom.spec.whatwg.org/#concept-event-listener-inner-invoke).
  const keyOf = descriptor(KeyboardEvent.prototype, "key").get;
  window.addEventListener("keydown", (event) => {
    if (apply(keyOf, event, none) === "Escape") post({ type: "${d}" }, "*");
  }, true);

  // A keystroke in the host never activates this frame, so only the frame's own focus or activation lets script move focus (https://html.spec.whatwg.org/multipage/interaction.html#tracking-user-activation).
  const hasFocus = document.hasFocus;
  const activation = navigator.userActivation;
  const isActive = descriptor(Object.getPrototypeOf(activation), "isActive").get;
  // Script can focus a nested browsing context to flip document.hasFocus() true with no user intent, so focus resting in one does not count as the frame's own focus (https://html.spec.whatwg.org/multipage/interaction.html#dom-document-hasfocus).
  const activeElement = descriptor(Document.prototype, "activeElement").get;
  const matches = Element.prototype.matches;
  const ownFocus = () => {
    if (!apply(hasFocus, document, none)) return false;
    const active = apply(activeElement, document, none);
    return active === null || !apply(matches, active, [nested]);
  };
  const focusAllowed = () => apply(isActive, activation, none) || ownFocus();
  for (const [holder, name] of [
    [HTMLElement.prototype, "focus"], [SVGElement.prototype, "focus"], [MathMLElement.prototype, "focus"], [window, "focus"],
    [HTMLInputElement.prototype, "select"], [HTMLTextAreaElement.prototype, "select"],
    [HTMLDialogElement.prototype, "show"], [HTMLDialogElement.prototype, "showModal"],
    [HTMLElement.prototype, "showPopover"], [HTMLElement.prototype, "togglePopover"],
    [HTMLFormElement.prototype, "requestSubmit"], [HTMLFormElement.prototype, "reportValidity"],
    [HTMLInputElement.prototype, "reportValidity"], [HTMLSelectElement.prototype, "reportValidity"],
    [HTMLTextAreaElement.prototype, "reportValidity"], [HTMLButtonElement.prototype, "reportValidity"],
  ]) {
    const original = holder[name];
    replace(holder, name, function () {
      return focusAllowed() ? apply(original, this, arguments) : undefined;
    });
  }
  // A scripted click on a label or a popover or command invoker moves focus through activation behavior, which a cancelled click skips (https://dom.spec.whatwg.org/#eventtarget-activation-behavior).
  // A listener sees the event retargeted to a shadow host, and a closed root's nodes are missing from its composed path, so every root gets this listener too (https://dom.spec.whatwg.org/#retarget).
  const composedPathOf = Event.prototype.composedPath;
  const nodeTypeOf = descriptor(Node.prototype, "nodeType").get;
  const preventDefault = Event.prototype.preventDefault;
  const listen = EventTarget.prototype.addEventListener;
  const gateScriptedClick = (event) => {
    if (event.isTrusted || focusAllowed()) return;
    const path = apply(composedPathOf, event, none);
    for (let index = 0; index < path.length; index += 1) {
      const node = path[index];
      if (node === window || apply(nodeTypeOf, node, none) !== 1) continue;
      if (apply(matches, node, ["label, [popovertarget], [commandfor]"])) {
        apply(preventDefault, event, none);
        return;
      }
    }
  };
  apply(listen, window, ["click", gateScriptedClick, true]);

  // All visualization frames share one renderer, which loses its oldest WebGL context past a fixed cap (https://source.chromium.org/chromium/chromium/src/+/main:third_party/blink/renderer/modules/webgl/webgl_rendering_context_base.cc).
  const webglTypes = { __proto__: null, webgl: true, webgl2: true, "experimental-webgl": true };
  const webglCanvases = new WeakSet();
  const holdsWebgl = WeakSet.prototype.has;
  const markWebgl = WeakSet.prototype.add;
  let webglContexts = 0;
  let isRefusalPosted = false;
  const withoutRedundantAntialias = (attributes) =>
    window.devicePixelRatio >= 2 ? { __proto__: attributes ?? null, antialias: false } : attributes;
  for (const canvas of [HTMLCanvasElement, OffscreenCanvas]) {
    const getContext = canvas.prototype.getContext;
    replace(canvas.prototype, "getContext", function (type, attributes) {
      const kind = "" + type;
      if (webglTypes[kind] !== true || apply(holdsWebgl, webglCanvases, [this])) {
        return apply(getContext, this, [kind, attributes]);
      }
      if (webglContexts >= ${e}) {
        if (!isRefusalPosted) {
          isRefusalPosted = true;
          post({ type: "${n}" }, "*");
        }
        return null;
      }
      const context = apply(getContext, this, [kind, withoutRedundantAntialias(attributes)]);
      if (context !== null) {
        apply(markWebgl, webglCanvases, [this]);
        webglContexts += 1;
      }
      return context;
    });
  }

  // ICE gathering reaches STUN and TURN servers outside Fetch, so connect-src does not stop it (https://github.com/w3c/webappsec-csp/issues/92).
  delete window.RTCPeerConnection;
  delete window.webkitRTCPeerConnection;

  // A nested browsing context runs in a fresh realm this guard never patched, and a closed shadow root is hidden from the document, so observe every root (https://dom.spec.whatwg.org/#shadowroot-mode).
  const Observer = MutationObserver;
  const observe = MutationObserver.prototype.observe;
  const lengthOf = descriptor(NodeList.prototype, "length").get;
  const itemOf = NodeList.prototype.item;
  const removeNode = Element.prototype.remove;
  const everyInsertion = { __proto__: null, childList: true, subtree: true };
  const guardRoot = (root, query) => {
    const sweep = () => {
      const found = apply(query, root, [nested]);
      for (let index = apply(lengthOf, found, none) - 1; index >= 0; index -= 1) {
        apply(removeNode, apply(itemOf, found, [index]), none);
      }
    };
    sweep();
    apply(observe, new Observer(sweep), [root, everyInsertion]);
  };
  guardRoot(document, Document.prototype.querySelectorAll);
  const queryFragment = DocumentFragment.prototype.querySelectorAll;
  const attachShadow = Element.prototype.attachShadow;
  replace(Element.prototype, "attachShadow", function () {
    const root = apply(attachShadow, this, arguments);
    guardRoot(root, queryFragment);
    apply(listen, root, ["click", gateScriptedClick, true]);
    return root;
  });

  // These sinks attach declarative shadow roots, unlike innerHTML and DOMParser (https://html.spec.whatwg.org/multipage/dynamic-markup-insertion.html#dom-element-sethtmlunsafe).
  // A sink the browser lacks stays absent: defined here it would be non-configurable, and a guard that runs later could not wrap it.
  for (const holder of [Element.prototype, ShadowRoot.prototype]) {
    if (descriptor(holder, "setHTMLUnsafe") === undefined) continue;
    const setInnerHTML = descriptor(holder, "innerHTML").set;
    replace(holder, "setHTMLUnsafe", function (html) {
      apply(setInnerHTML, this, [html]);
    });
  }
  const Parser = DOMParser;
  const parseFromString = DOMParser.prototype.parseFromString;
  if (descriptor(Document, "parseHTMLUnsafe") !== undefined) {
    replace(Document, "parseHTMLUnsafe", (html) => apply(parseFromString, new Parser(), [html, "text/html"]));
  }
})();`}var te=`default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data: blob:; font-src data:; connect-src 'none'; object-src 'none'; worker-src 'none'; media-src 'none'; frame-src 'none'; form-action 'none'; base-uri 'none'`,p=1500,m=1e3,h=2e3,g={name:`start`,ms:1e4},ne={name:`settle`,ms:p},re={kind:`loading`,errors:[],isOnScreen:!1};function _(e){return e.kind!==`console`}function v(e,t){return{kind:`settled`,outcome:`failed`,failure:e,errors:t}}function y(e){let t=e.findLast(_);return t===void 0?null:{kind:`script-error`,message:t.message}}function b(e,t){if(e>0)return{kind:`settled`,outcome:`rendered`,contentHeightPx:e,errors:t};let n=y(t);return n===null?{kind:`settled`,outcome:`blank`,contentHeightPx:e,errors:t}:v(n,t)}function x(e,t){if(e.kind===`settled`)return e;switch(t.kind){case`on-screen`:return e.kind===`loading`&&e.isOnScreen!==t.isOnScreen?{...e,isOnScreen:t.isOnScreen}:e;case`height`:{if(e.kind===`settling`)return e.contentHeightPx===t.contentHeightPx?e:{...e,contentHeightPx:t.contentHeightPx};let n=t.contentHeightPx===0?y(e.errors):null;return n===null?{kind:`settling`,contentHeightPx:t.contentHeightPx,errors:e.errors}:v(n,e.errors)}case`error`:return _(t.error)?{...e,errors:[...e.errors.slice(0,9),t.error]}:e.errors.length<10?{...e,errors:[...e.errors,t.error]}:e;case`elapsed`:return e.kind===`settling`?b(e.contentHeightPx,e.errors):e.isOnScreen?v({kind:`start-timeout`},e.errors):e}}function S(e){switch(e.kind){case`loading`:return e.isOnScreen?g:null;case`settling`:return ne;case`settled`:return null}}var C=2e3,w=e({VISUALIZATION_DOCUMENTED_TOKENS:()=>D,VISUALIZATION_POINTER_LEFT_MESSAGE:()=>L,buildVisualizationDocument:()=>pe,isVisualizationThemeVariables:()=>k,opaqueOver:()=>$,parseVisualizationFragment:()=>ie,parseVisualizationFrameMessage:()=>V,placeVisualizationLabel:()=>Z,visualizationBoundsMessage:()=>z,visualizationHeightReporterScript:()=>K,visualizationInlineBounds:()=>R}),T=.01,E=10,D={text:[`--sand-text-primary`,`--sand-text-secondary`,`--sand-text-tertiary`],surfaces:[`--sand-bg-chrome`,`--sand-bg-elevated`,`--sand-bg-secondary`],lines:[`--sand-border-secondary-translucent`,`--sand-border-tertiary-translucent`],"accent and status":[`--sand-text-accent-primary`,`--sand-text-success-primary`,`--sand-text-warn-primary`,`--sand-text-danger-primary`],series:[`--sand-dataviz-0`,`--sand-dataviz-5`,`--sand-dataviz-3`,`--sand-dataviz-4`,`--sand-dataviz-2`,`--sand-dataviz-1`,`--sand-dataviz-6`,`--sand-dataviz-7`]},O=[...Object.values(D).flat(),`--sand-shadow-popover`,`--cursor-font-family-sans`];function k(e){return O.every(t=>Object.hasOwn(e,t))}function ie(e){let t=e,n=[];for(let e of o){let r=u[e];t.includes(r)&&(t=t.replaceAll(r,``),n.push(e))}return{html:t,runtimes:n}}var A=`visualization-wheel`,j=`visualization-engaged`,M=`visualization-hover`,N=`visualization-error`,P=`visualization-state`,F=`visualization-pointer-left`,I=`visualization-bounds`,L=Object.freeze({type:F});function R(e){return{height:e??680,maxHeight:680}}function z(e){return{type:I,height:e.height,maxHeight:e.maxHeight}}function B(e){return typeof e==`number`&&Number.isFinite(e)?e:void 0}function V(e){if(!ee(e))return null;switch(e.type){case i:{let t=r(e);return t===null?null:{kind:`height`,contentHeightPx:t}}case A:return{kind:`wheel`,deltaMode:B(e.deltaMode)??0,deltaX:B(e.deltaX)??0,deltaY:B(e.deltaY)??0};case j:return{kind:`engaged`};case M:return{kind:`hover`};case d:return{kind:`escape`};case N:{if(e.kind!==`exception`&&e.kind!==`rejection`&&e.kind!==`console`||typeof e.message!=`string`)return null;let t=typeof e.stack==`string`&&e.stack.length>0?e.stack.slice(0,h):void 0;return{kind:`error`,error:{kind:e.kind,message:e.message.slice(0,m),...t===void 0?{}:{stack:t}}}}default:return null}}function H(e){return Math.round(e.lineHeight/e.fontSize*1e4)/1e4}function U(e){return`font-size: ${e.fontSize}px; line-height: ${H(e)}; letter-spacing: ${e.letterSpacingEm}em;`}function W({body:e,small:t,label:n,h1:r,h2:i,h3:a}){return`
html { color-scheme: light; overflow: hidden; }
html[data-theme="dark"] { color-scheme: dark; }
html, body { margin: 0; background: transparent; }
* { box-sizing: border-box; }
body {
  overflow: visible;
  padding: 20px;
  color: var(--sand-text-primary);
  font-family: var(--cursor-font-family-sans);
  ${U(e)}
}
main { display: block; width: 100%; }
:where(svg) { overflow: visible; }
:where(svg text:not([fill])) { fill: currentColor; }
a { color: var(--sand-text-accent-primary); text-decoration: none; }
:is(h1, h2, h3) { margin: 0 0 8px; font-weight: 500; text-wrap: balance; }
:is(h1, h2, h3):not(:first-child) { margin-top: 24px; }
h1 { ${U(r)} }
h2 { ${U(i)} }
h3 { ${U(a)} }
p { margin: 4px 0 8px; }
p:first-child { margin-top: 0; }
p:last-child { margin-bottom: 0; }
.vis-row { display: flex; flex-wrap: wrap; align-items: center; gap: 12px; }
.vis-column { display: flex; flex-direction: column; gap: 12px; }
.vis-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(max(180px, 24%), 1fr)); gap: 8px; }
.vis-card {
  padding: 12px 16px;
  border: 1px solid var(--sand-border-secondary-translucent);
  border-radius: ${l.r8}px;
  background: var(--sand-bg-elevated);
  color: var(--sand-text-primary);
}
.vis-text-muted { color: var(--sand-text-secondary); }
:is(small, .vis-text-small) { ${U(t)} }
:where(svg .domain, svg .tick line) { stroke: var(--sand-border-secondary-translucent); }
:where(svg .tick text) {
  fill: var(--sand-text-secondary);
  font-family: var(--cursor-font-family-sans);
  ${U(n)}
  font-variant-numeric: tabular-nums;
}
:is(.vis-grid-x, .vis-grid-y) line, line:is(.vis-grid-x, .vis-grid-y) { stroke: var(--sand-border-tertiary-translucent); stroke-width: 1px; }
:is(.vis-grid-x, .vis-grid-y) .domain { display: none; }
.vis-label, .vis-label-muted { color: var(--sand-text-primary); ${U(n)} }
.vis-label-muted { color: var(--sand-text-secondary); }
.vis-value-label {
  color: var(--sand-text-primary);
  ${U(n)}
  font-variant-numeric: tabular-nums;
  -webkit-text-stroke: 4px var(--sand-bg-chrome);
  paint-order: stroke fill;
}
svg .vis-value-label {
  -webkit-text-stroke-width: 0;
  stroke: var(--sand-bg-chrome);
  stroke-width: 4px;
  stroke-linejoin: round;
}
.vis-tooltip {
  position: absolute;
  z-index: 50;
  width: max-content;
  max-width: 260px;
  padding: 8px 12px;
  border: 1px solid var(--sand-border-secondary-translucent);
  border-radius: ${l.r8}px;
  background: var(--sand-bg-elevated);
  color: var(--sand-text-primary);
  box-shadow: var(--sand-shadow-popover);
  ${U(n)}
  overflow-wrap: break-word;
  pointer-events: none;
  user-select: none;
}
.vis-tooltip-label { color: var(--sand-text-secondary); }
.vis-tooltip-value { color: var(--sand-text-primary); font-weight: 500; font-variant-numeric: tabular-nums; }
`.trim()}function G(){return`(function () {
  const host = window.parent;
  const sendToHost = host.postMessage.bind(host);
  const postToHost = (message) => sendToHost(message, "*");
  const read = (value, key) => {
    try {
      return value !== null && (typeof value === "object" || typeof value === "function")
        ? value[key]
        : undefined;
    } catch {
      return undefined;
    }
  };
  const text = (value) => {
    if (value === undefined || value === null) return undefined;
    try {
      return String(value);
    } catch {
      return undefined;
    }
  };
  const describe = (value) => {
    const message = text(read(value, "message"));
    if (message === undefined) return text(value) || "";
    const name = text(read(value, "name"));
    return name ? name + ": " + message : message;
  };
  const postError = (kind, message, stack) => {
    const stackText = text(stack);
    postToHost({
      type: "${N}",
      kind: kind,
      message: (message || "").slice(0, ${m}),
      stack: stackText === undefined ? undefined : stackText.slice(0, ${h}),
    });
  };
  window.addEventListener("error", (event) => {
    const error = event.error;
    const message = text(event.message) || text(read(error, "message"));
    if (error == null && message && message.startsWith("ResizeObserver loop")) return;
    postError("exception", message, read(error, "stack"));
  });
  window.addEventListener("unhandledrejection", (event) => {
    postError("rejection", describe(event.reason), read(event.reason, "stack"));
  });

  const logError = console.error;
  const now = Date.now;
  let consoleWindowStartMs = -Infinity;
  let consoleWindowCount = 0;
  console.error = function () {
    try {
      const nowMs = now();
      if (nowMs - consoleWindowStartMs >= 1000) {
        consoleWindowStartMs = nowMs;
        consoleWindowCount = 0;
      }
      if (consoleWindowCount < ${E}) {
        consoleWindowCount += 1;
        const parts = [];
        let stack;
        for (let index = 0; index < arguments.length; index += 1) {
          parts.push(describe(arguments[index]));
          const argumentStack = read(arguments[index], "stack");
          if (stack === undefined && typeof argumentStack === "string") stack = argumentStack;
        }
        postError("console", parts.join(" "), stack);
      }
    } catch {}
    return Reflect.apply(logError, this, arguments);
  };

  ${K(40)}

  const canScrollY = (node, deltaY) => {
    if (deltaY < 0) return node.scrollTop > 0;
    if (deltaY > 0) return node.scrollTop + node.clientHeight < node.scrollHeight - 1;
    return false;
  };
  const scrollsWith = (node, horizontal, deltaY) => {
    const style = window.getComputedStyle(node);
    const overflow = horizontal ? style.overflowX : style.overflowY;
    if (overflow === "hidden" || overflow === "visible") return false;
    return horizontal ? node.scrollWidth - node.clientWidth > 1 : canScrollY(node, deltaY);
  };
  const frameConsumes = (event) => {
    const horizontal = Math.abs(event.deltaX) > Math.abs(event.deltaY);
    for (let node = event.target; node; node = node.parentNode) {
      if (!(node instanceof Element)) continue;
      if (node === document.documentElement || node === document.body) continue;
      if (scrollsWith(node, horizontal, event.deltaY)) return true;
    }
    return false;
  };
  let wheelRoute = "forwarding";
  let isHovered = false;
  window.addEventListener("pointerdown", () => {
    if (wheelRoute === "engaged") return;
    wheelRoute = "engaged";
    postToHost({ type: "${j}" });
  }, true);
  window.addEventListener("pointermove", () => {
    if (isHovered) return;
    isHovered = true;
    postToHost({ type: "${M}" });
  }, true);
  window.addEventListener("message", (event) => {
    if (event.source !== host || read(event.data, "type") !== "${F}") return;
    wheelRoute = "forwarding";
    isHovered = false;
  });
  window.addEventListener("blur", () => {
    wheelRoute = "forwarding";
  });
  window.addEventListener("keydown", (event) => {
    if (event.key === "Escape") wheelRoute = "forwarding";
  }, true);
  window.addEventListener("wheel", (event) => {
    if (wheelRoute === "engaged" || frameConsumes(event)) return;
    event.preventDefault();
    event.stopImmediatePropagation();
    if (event.ctrlKey) return;
    postToHost({ type: "${A}", deltaMode: event.deltaMode, deltaX: event.deltaX, deltaY: event.deltaY });
  }, { capture: true, passive: false });

  document.addEventListener("click", (event) => {
    const anchor = event.target instanceof Element ? event.target.closest("a[href]") : null;
    if (anchor) event.preventDefault();
  }, true);
})();`}function K(e,t){return`(function () {
  const host = window.parent;
  const sendToHost = host.postMessage.bind(host);
  let lastHeight = -1;
  let heightRaf = 0;
  const padding = ${e};
  const wholePx = (px) => Math.max(0, Math.ceil(px - ${T}));
  const measureContentHeight = () => {
    const body = document.body;
    const main = document.querySelector("main");
    if (!body && !main) {
      const docEl = document.documentElement;
      return wholePx(Math.max(docEl.scrollHeight, docEl.offsetHeight) - padding);
    }
    return wholePx(Math.max(
      ((body && body.scrollHeight) || 0) - padding,
      ((body && body.getBoundingClientRect().height) || 0) - padding,
      (main && main.scrollHeight) || 0,
      (main && main.getBoundingClientRect().height) || 0
    ));
  };
  const postHeight = () => {
    heightRaf = 0;
    ${t===void 0?``:`if (document.documentElement.hasAttribute(${JSON.stringify(t)})) return;`}
    const height = measureContentHeight();
    if (height === lastHeight) return;
    lastHeight = height;
    sendToHost({ type: "${i}", height: height }, "*");
  };
  const scheduleHeight = () => {
    if (heightRaf) return;
    heightRaf = requestAnimationFrame(postHeight);
  };
  window.addEventListener("load", scheduleHeight);
  window.addEventListener("resize", scheduleHeight, { passive: true });
  const resizeObserver = new ResizeObserver(scheduleHeight);
  const observedNodes = new WeakSet();
  const observeContent = () => {
    for (const node of [document.documentElement, document.body, document.querySelector("main")]) {
      if (node && !observedNodes.has(node)) {
        observedNodes.add(node);
        resizeObserver.observe(node);
      }
    }
  };
  observeContent();
  new MutationObserver(() => {
    observeContent();
    scheduleHeight();
  }).observe(document.documentElement, { childList: true, subtree: true, characterData: true, attributes: true });
  scheduleHeight();
})();`}function q(e){return e.replaceAll(`&`,`&amp;`).replaceAll(`<`,`&lt;`).replaceAll(`>`,`&gt;`)}function J(e,t){let n=t===`script`?/<\/script/gi:/<\/style/gi;return e.replace(n,`<\\/${t}`)}function Y(e){return`<style>${J(e,`style`)}</style>`}function X(e){return`<script>${J(e,`script`)}<\/script>`}function ae(e){return e.replace(/(?<=[\s/"'])shadowrootmode(?=[\s/>=]|$)/gi,`data-shadowrootmode-blocked`)}function oe(e){return`:root {\n${Object.entries(e).map(([e,t])=>`  ${e}: ${t};`).join(`
`)}\n}`}function Z({point:e,canvas:t,root:n,label:r}){if(e.z<-1||e.z>1)return null;let i=t.left+(e.x+1)/2*t.width,a=t.top+(1-e.y)/2*t.height;return{left:Math.max(8,Math.min(i-r.width/2,n.width-8-r.width)),top:Math.max(8,Math.min(a-r.height/2,n.height-8-r.height))}}var se=200;function Q(e){return`(function () {
  const place = ${Z.toString()};
  const tones = Object.assign(Object.create(null), {
    default: "var(--sand-text-primary)",
    muted: "var(--sand-text-secondary)",
    accent: "var(--sand-text-accent-primary)",
  });
  const labelCss = "position: absolute; left: 0; top: 0; white-space: nowrap; pointer-events: none;"
    + " font: 500 ${e.fontSize}px/${H(e)} var(--cursor-font-family-sans);"
    + " -webkit-text-stroke: 4px var(--sand-bg-chrome); paint-order: stroke fill;";
  return {
    labels: (root, camera) => {
      if (getComputedStyle(root).position === "static") root.style.position = "relative";
      const layer = document.createElement("div");
      layer.style.cssText = "position: absolute; inset: 0; overflow: hidden; pointer-events: none;";
      root.append(layer);
      const entries = new Map();
      const projected = new THREE.Vector3();
      const drop = (key) => {
        entries.get(key)?.element.remove();
        entries.delete(key);
      };
      return {
        add: (text, position, options) => {
          const key = String(text);
          let entry = entries.get(key);
          if (entry === undefined) {
            const element = document.createElement("div");
            element.textContent = key;
            element.style.cssText = labelCss;
            layer.append(element);
            entry = { element: element, position: position };
            entries.set(key, entry);
            if (entries.size > ${se}) drop(entries.keys().next().value);
          }
          entry.position = position;
          entry.element.style.color = tones[options?.tone] ?? tones.default;
          const added = entry;
          return {
            remove: () => {
              if (entries.get(key) === added) drop(key);
            },
          };
        },
        update: () => {
          const rootBox = root.getBoundingClientRect();
          const canvasElement = root.querySelector("canvas");
          const canvasBox = canvasElement === null ? rootBox : canvasElement.getBoundingClientRect();
          const canvas = {
            left: canvasBox.left - rootBox.left - root.clientLeft,
            top: canvasBox.top - rootBox.top - root.clientTop,
            width: canvasBox.width,
            height: canvasBox.height,
          };
          const size = { width: root.clientWidth, height: root.clientHeight };
          const placed = [...entries.values()].map((entry) => {
            projected.set(entry.position.x, entry.position.y, entry.position.z).project(camera);
            const label = { width: entry.element.offsetWidth, height: entry.element.offsetHeight };
            return { element: entry.element, at: place({ point: projected, canvas: canvas, root: size, label: label }) };
          });
          for (const { element, at } of placed) {
            element.style.visibility = at === null ? "hidden" : "visible";
            if (at !== null) element.style.transform = "translate(" + at.left + "px, " + at.top + "px)";
          }
        },
      };
    },
  };
})()`}var ce=/^#[0-9a-f]{6}([0-9a-f]{2})?$/i;function $({color:e,backdrop:t}){let n=ce.exec(e);if(n===null)return;let r=n[1];if(r===void 0)return e;let i=(e,t)=>Number.parseInt(e.slice(t,t+2),16),a=Number.parseInt(r,16)/255;return`#${[1,3,5].map(n=>Math.round(i(e,n)*a+i(t,n)*(1-a))).map(e=>e.toString(16).padStart(2,`0`)).join(``)}`}function le(e){return`(function () {
  const host = window.parent;
  const root = document.documentElement;
  let current = ${a(e)};
  const width = () => Math.max(0, root.clientWidth - 40);
  const publish = () => {
    root.style.setProperty("--sand-viz-width", width() + "px");
    root.style.setProperty("--sand-viz-height", current.height + "px");
    root.style.setProperty("--sand-viz-max-height", current.maxHeight + "px");
  };
  const size = (value) => typeof value === "number" && value >= 0 && value <= ${t} ? value : undefined;
  publish();
  window.addEventListener("resize", publish, { passive: true });
  window.addEventListener("message", (event) => {
    const data = event.data;
    if (event.source !== host || data === null || typeof data !== "object" || data.type !== "${I}") return;
    const height = size(data.height);
    const maxHeight = size(data.maxHeight);
    if (height === undefined || maxHeight === undefined) return;
    if (height === current.height && maxHeight === current.maxHeight) return;
    current = { height: height, maxHeight: maxHeight };
    window.dispatchEvent(new Event("resize"));
  }, true);
  return Object.freeze({
    get height() {
      return current.height;
    },
    get maxHeight() {
      return current.maxHeight;
    },
    get width() {
      return width();
    },
  });
})()`}function ue(){return`(function () {
  const host = window.parent;
  let pending;
  let scheduled = false;
  const flush = () => {
    scheduled = false;
    host.postMessage({ type: "${P}", state: pending }, "*");
  };
  return (value) => {
    let json;
    try {
      json = JSON.stringify(value);
    } catch (error) {
      console.error("SandViz.setState takes a JSON-serializable value.", error);
      return;
    }
    if (typeof json !== "string") {
      console.error("SandViz.setState takes a JSON-serializable value.");
      return;
    }
    if (json.length > ${C}) {
      console.error("SandViz.setState refused " + json.length + " characters of JSON. The limit is ${C}.");
      return;
    }
    pending = json;
    if (scheduled) return;
    scheduled = true;
    setTimeout(flush, 250);
  };
})()`}function de(e,t,n,r){let i=Object.fromEntries(Object.entries(e).flatMap(([t,n])=>{let r=$({color:n,backdrop:e[`--sand-bg-chrome`]});return r===void 0?[]:[[t,r]]})),o=D.series.map(t=>e[t]),s=[`tokens: Object.freeze(${a(e)})`,`series: series`,`color: (index) => series[index % series.length]`,`solid: Object.freeze(${a(i)})`,`bounds: ${le(r)}`,`setState: ${ue()}`,...n.includes(`three`)?[`...${Q(t.label)}`]:[]];return`(function () {
const series = Object.freeze(${a(o)});
window.SandViz = Object.freeze({\n  ${s.join(`,
  `)},\n});
})();`}function fe(e,t){let n=t[e];return s(n!==void 0,`visualization runtime ${e} was not loaded`),X(n)}function pe(e){let t=[`<meta http-equiv="Content-Security-Policy" content="${te}">`,`<meta charset="utf-8">`,`<title>${q(e.title)}</title>`,Y(oe(e.themeVariables)),Y(W(e.typography)),X(f(c.card)),X(G()),...e.fragment.runtimes.map(t=>fe(t,e.runtimeSources)),X(de(e.themeVariables,e.typography,e.fragment.runtimes,R(e.contentHeightPx)))];return`<!DOCTYPE html>
<html lang="en" data-theme="${e.theme}">
<head>
${t.join(`
`)}
</head>
<body>
<main>${ae(e.fragment.html)}</main>
</body>
</html>`}export{K as a,re as c,f as d,z as i,x as l,k as n,R as o,V as r,w as s,L as t,S as u};
//# debugId=49a03002-e86f-4639-8da2-f1ef3ab7680e
