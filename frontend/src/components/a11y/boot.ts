// Inline script run before first paint so saved reading settings never flash the default look.
// Keep the attribute names in sync with applySettings() in settings.ts.
export const A11Y_BOOT_SCRIPT = `(function(){try{
var raw=localStorage.getItem("zs.a11y.v1");if(!raw)return;var s=JSON.parse(raw),e=document.documentElement,m=function(q){return matchMedia(q).matches};
var lh={comfortable:1.75,extra:2.1}[s.lineHeight];
if(typeof s.fontScale==="number")e.style.setProperty("--a11y-font-scale",String(s.fontScale));
if(lh)e.style.setProperty("--a11y-line-height",String(lh));
e.dataset.a11yFont=s.font||"default";e.dataset.a11yLh=s.lineHeight||"default";
e.dataset.a11yContrast=s.contrast==="high"||s.contrast==="normal"?s.contrast:(m("(prefers-contrast: more)")?"high":"normal");
e.dataset.a11yMotion=s.motion==="reduce"?"reduce":(m("(prefers-reduced-motion: reduce)")?"reduce":"normal");
}catch(_){}})();`;
