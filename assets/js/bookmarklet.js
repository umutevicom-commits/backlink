/* Form-fill helper ("bookmarklet"). It runs only when the USER clicks it on a comment page they opened themselves.
   It fills visible name / e-mail / comment fields and stops there: it never presses "submit", never touches CAPTCHAs,
   hidden (honeypot) fields or the website/URL field. The e-mail lives only in the bookmark inside the user's browser. */
const enc = new TextEncoder();
/** Comment text → URL-fragment payload (the fragment is never sent to the server). */
export const encodePayload = text => encodeURIComponent(btoa(String.fromCharCode(...enc.encode(String(text)))));
/** Adds the payload to a page URL as #bbc=… (replaces any existing fragment). */
export function withPayload(url, text) { const u = new URL(url); u.hash = "bbc=" + encodePayload(text); return u.href; }

const BODY = `(function(N,E,M){
function vis(e){var r=e.getBoundingClientRect(),s=getComputedStyle(e);return r.width>2&&r.height>2&&s.visibility!="hidden"&&s.display!="none"&&e.type!="hidden"&&!e.disabled&&!e.readOnly}
function set(e,v){var d=Object.getOwnPropertyDescriptor(Object.getPrototypeOf(e),"value");if(d&&d.set)d.set.call(e,v);else e.value=v;e.dispatchEvent(new Event("input",{bubbles:true}));e.dispatchEvent(new Event("change",{bubbles:true}))}
function go(c){
var tas=[].slice.call(document.querySelectorAll("textarea")).filter(vis);
var ta=tas.filter(function(t){return /comment|yorum|message|reply|respond/i.test(t.name+" "+t.id)})[0]||tas[0];
if(!ta){alert(M.nobox);return}
var f=ta.form||document;
[].slice.call(f.querySelectorAll("input")).filter(vis).forEach(function(i){
var k=(i.name+" "+i.id+" "+(i.autocomplete||"")).toLowerCase();
if(i.type=="email"||/e-?mail/.test(k)){if(E&&!i.value)set(i,E)}
else if((i.type=="text"||i.type=="")&&/author|name|isim|nick/.test(k)&&!/user|url|site|web|phone|captcha/.test(k)){if(N&&!i.value)set(i,N)}});
set(ta,c);ta.scrollIntoView({block:"center"});ta.focus();alert(M.done)}
var m=/[#&]bbc=([^&]+)/.exec(location.hash),c="";
try{if(m)c=new TextDecoder().decode(Uint8Array.from(atob(decodeURIComponent(m[1])),function(x){return x.charCodeAt(0)}))}catch(e){}
if(c)return go(c);
if(navigator.clipboard&&navigator.clipboard.readText){navigator.clipboard.readText().then(function(t){t&&t.trim()?go(t):alert(M.empty)},function(){alert(M.noclip)})}else alert(M.noclip)
})`;

/** Builds the javascript: URL for the bookmark. `msgs` = {done, nobox, empty, noclip} in the UI language. */
export function buildBookmarklet(name, email, msgs) {
  const j = v => JSON.stringify(String(v ?? "")).replace(/</g, "\\u003c");
  return "javascript:" + encodeURIComponent(`${BODY}(${j(name)},${j(email)},${JSON.stringify(msgs).replace(/</g, "\\u003c")});`);
}
