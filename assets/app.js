(() => {
"use strict";
const KEY="boardblog-backlink-studio-v3";
const DEFAULT_TARGET="https://www.boardblog.net/olultursun";
const $=id=>document.getElementById(id);
const esc=v=>String(v??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const validUrl=value=>{try{const u=new URL(value);return (u.protocol==="https:"||u.protocol==="http:")&&!!u.hostname;}catch{return false;}};
let db={prospects:[],drafts:[],links:[]};
function persist(){try{localStorage.setItem(KEY,JSON.stringify(db));}catch(e){alert("Tarayıcı depolaması dolu veya kapalı. Lütfen JSON yedeği al.");}metrics();}
function load(){try{const raw=JSON.parse(localStorage.getItem(KEY)||"{}");db={prospects:Array.isArray(raw.prospects)?raw.prospects:[],drafts:Array.isArray(raw.drafts)?raw.drafts:[],links:Array.isArray(raw.links)?raw.links:[]};}catch{db={prospects:[],drafts:[],links:[]};}}
function id(){return (crypto?.randomUUID?.()||("id-"+Date.now()+"-"+Math.random().toString(36).slice(2)));}
function download(name,content,type){const blob=new Blob([content],{type});const url=URL.createObjectURL(blob);const a=document.createElement("a");a.href=url;a.download=name;document.body.append(a);a.click();a.remove();URL.revokeObjectURL(url);}
function metrics(){$("statProspects").textContent=db.prospects.length;$("statActive").textContent=db.prospects.filter(p=>!["Yayınlandı","Uygun değil"].includes(p.status)).length;$("statLive").textContent=db.links.filter(l=>l.status==="Yayında").length;$("statDrafts").textContent=db.drafts.length;}
function queryTemplates(){
 const niche=$("niche").value.trim()||"technology";const lang=$("language").value;
 const langPart=lang==="tr"?"":lang==="all"?" -site:": " ";
 const terms=[
  `"${niche}" blog "Leave a Reply"`,
  `"${niche}" blog "Post a Comment"`,
  `"${niche}" "comments are closed" -closed`,
  `"${niche}" "comment policy" blog`,
  `"${niche}" "guest post guidelines"`,
  `"${niche}" "write for us"`,
  `"${niche}" "community discussion"`,
  `"${niche}" "resources" "submit a site"`
 ];
 return terms.map(t=>t+langPart);
}
function renderQueries(){
 const engine=$("engine").value;const base={google:"https://www.google.com/search?q=",bing:"https://www.bing.com/search?q=",ddg:"https://duckduckgo.com/?q="}[engine];
 $("queryList").innerHTML=queryTemplates().map(q=>`<a class="query-chip" target="_blank" rel="noopener noreferrer" href="${base+encodeURIComponent(q)}">${esc(q)}</a>`).join("");
}
function addProspect(p){db.prospects.unshift({...p,id:id(),created:new Date().toISOString()});persist();renderProspects();}
function renderProspects(){
 const q=$("filterText").value.toLowerCase(),status=$("filterStatus").value,type=$("filterType").value;
 const rows=db.prospects.filter(p=>(!q||[p.name,p.url,p.notes,p.type].join(" ").toLowerCase().includes(q))&&(!status||p.status===status)&&(!type||p.type===type));
 $("emptyProspects").hidden=rows.length>0;
 $("prospectList").innerHTML=rows.map(p=>`<article class="prospect"><div><h3>${esc(p.name)}</h3><a href="${esc(p.url)}" target="_blank" rel="noopener noreferrer">${esc(p.url)}</a><div class="prospect-meta"><span class="pill">${esc(p.type)}</span><span class="pill">${esc(p.status)}</span><span class="pill">${new Date(p.created).toLocaleDateString("tr-TR")}</span></div><p>${esc(p.notes||"Not eklenmedi.")}</p></div><div class="prospect-actions"><select aria-label="Durumu güncelle" data-status="${esc(p.id)}">${["Yeni","İnceleniyor","Uygun","Katkı hazır","Gönderildi","Yayınlandı","Uygun değil"].map(s=>`<option ${s===p.status?"selected":""}>${s}</option>`).join("")}</select><button class="btn btn-outline" data-edit="${esc(p.id)}">Editöre aktar</button><button class="btn btn-danger" data-delete="${esc(p.id)}">Sil</button></div></article>`).join("");
}
function renderDrafts(){
 $("draftList").innerHTML=db.drafts.map(d=>`<div class="draft-row"><div><b>${esc(d.site||"İsimsiz kaynak")} · ${esc(d.topic)}</b><p>${esc(d.text.slice(0,240))}${d.text.length>240?"…":""}</p><span class="pill">${new Date(d.created).toLocaleDateString("tr-TR")}</span></div><div class="actions"><button class="btn btn-outline" data-load-draft="${esc(d.id)}">Aç</button><button class="btn btn-danger" data-delete-draft="${esc(d.id)}">Sil</button></div></div>`).join("")||'<p class="notice">Henüz kaydedilmiş katkı taslağı yok.</p>';
}
function renderLinks(){
 $("linkList").innerHTML=db.links.length?`<table><thead><tr><th>KAYNAK SAYFA</th><th>HEDEF</th><th>NİTELİK</th><th>DURUM</th><th></th></tr></thead><tbody>${db.links.map(l=>`<tr><td><a href="${esc(l.source)}" target="_blank" rel="noopener noreferrer">${esc(new URL(l.source).hostname)}</a></td><td><a href="${esc(l.target)}" target="_blank" rel="noopener noreferrer">BoardBlog ↗</a></td><td>${esc(l.type)}</td><td>${esc(l.status)}</td><td><button class="btn btn-danger" data-delete-link="${esc(l.id)}">Sil</button></td></tr>`).join("")}</tbody></table>`:'<p class="notice">Henüz backlink kaydı yok.</p>';
}
function openDialog(d){if(!d.open)d.showModal();}
function saveProspect(e){
 e.preventDefault();const name=$("pName").value.trim(),url=$("pUrl").value.trim();
 if(!name||!validUrl(url)){alert("Site adı ve geçerli bir http/https URL gir.");return;}
 addProspect({name,url,type:$("pType").value,status:$("pStatus").value,notes:$("pNotes").value.trim()});
 $("prospectDialog").close();$("prospectForm").reset();
}
function saveDraft(){
 const text=$("draftText").value.trim(),topic=$("draftTopic").value.trim();
 if(!text||!topic){alert("Konu ve katkı metni zorunludur.");return;}
 const url=$("draftUrl").value.trim(),target=$("draftLink").value.trim();
 if(url&&!validUrl(url)){alert("Kaynak yazı URL'si geçerli değil.");return;}
 if(target&&!validUrl(target)){alert("BoardBlog hedef URL'si geçerli değil.");return;}
 db.drafts.unshift({id:id(),site:$("draftSite").value.trim(),url,topic,point:$("draftPoint").value.trim(),text,target,created:new Date().toISOString()});persist();renderDrafts();alert("Taslak kaydedildi.");
}
function draftPayload(){const text=$("draftText").value.trim(),url=$("draftLink").value.trim();return text+(url?"\n\nİlgili kaynak: "+url:"");}
async function copyText(t){if(!t){alert("Kopyalanacak metin yok.");return;}try{await navigator.clipboard.writeText(t);alert("Panoya kopyalandı.");}catch{const ta=document.createElement("textarea");ta.value=t;document.body.append(ta);ta.select();document.execCommand("copy");ta.remove();alert("Panoya kopyalandı.");}}
function addLink(){
 const source=$("linkSource").value.trim(),target=$("linkTarget").value.trim();
 if(!validUrl(source)||!validUrl(target)){alert("Kaynak ve hedef için geçerli http/https adresleri gir.");return;}
 db.links.unshift({id:id(),source,target,type:$("linkType").value,status:$("linkStatus").value,created:new Date().toISOString()});persist();renderLinks();$("linkSource").value="";
}
function exportJson(){download("boardblog-backlink-studio-v3-backup.json",JSON.stringify({version:3,exported:new Date().toISOString(),data:db},null,2),"application/json;charset=utf-8");}
function csvCell(v){return '"'+String(v??"").replace(/"/g,'""')+'"';}
function exportCsv(){const head=["name","url","type","status","notes","created"];const lines=[head.join(","),...db.prospects.map(p=>head.map(k=>csvCell(p[k])).join(","))];download("boardblog-firsatlar-v3.csv","\ufeff"+lines.join("\r\n"),"text/csv;charset=utf-8");}
async function importJson(file){
 try{const parsed=JSON.parse(await file.text());const incoming=parsed.data||parsed;if(!Array.isArray(incoming.prospects)||!Array.isArray(incoming.drafts)||!Array.isArray(incoming.links))throw Error("Dosya V3 yedek formatında değil.");
 if(!confirm("İçe aktarma mevcut yerel kayıtların üzerine yazacak. Devam edilsin mi?"))return;
 db={prospects:incoming.prospects,drafts:incoming.drafts,links:incoming.links};persist();renderAll();alert("Yedek başarıyla içe aktarıldı.");
 }catch(e){alert("Yedek okunamadı: "+e.message);}finally{$("importFile").value="";}
}
function renderAll(){renderQueries();renderProspects();renderDrafts();renderLinks();metrics();}
function bind(){
 $("searchBtn").addEventListener("click",()=>{renderQueries();const links=[...$("queryList").querySelectorAll("a")];links.forEach((a,i)=>setTimeout(()=>window.open(a.href,"_blank","noopener,noreferrer"),i*180));});
 $("niche").addEventListener("input",renderQueries);$("language").addEventListener("change",renderQueries);$("engine").addEventListener("change",renderQueries);
 ["filterText","filterStatus","filterType"].forEach(k=>$(k).addEventListener(k==="filterText"?"input":"change",renderProspects));
 $("addProspectBtn").addEventListener("click",()=>openDialog($("prospectDialog")));
 $("prospectForm").addEventListener("submit",saveProspect);
 $("prospectList").addEventListener("change",e=>{const idv=e.target.dataset.status;if(!idv)return;const p=db.prospects.find(x=>x.id===idv);if(p){p.status=e.target.value;persist();renderProspects();}});
 $("prospectList").addEventListener("click",e=>{
  const del=e.target.closest("[data-delete]");if(del){db.prospects=db.prospects.filter(p=>p.id!==del.dataset.delete);persist();renderProspects();return;}
  const edit=e.target.closest("[data-edit]");if(edit){const p=db.prospects.find(x=>x.id===edit.dataset.edit);if(p){$("draftSite").value=p.name;$("draftUrl").value=p.url;$("draftTopic").value=p.type+" — "+p.name;$("draftPoint").focus();$("editor").scrollIntoView({behavior:"smooth"});}}
 });
 $("saveDraft").addEventListener("click",saveDraft);$("copyDraft").addEventListener("click",()=>copyText(draftPayload()));
 $("clearDraft").addEventListener("click",()=>["draftSite","draftUrl","draftTopic","draftPoint","draftText"].forEach(k=>$(k).value=""));
 $("draftList").addEventListener("click",e=>{const del=e.target.closest("[data-delete-draft]");if(del){db.drafts=db.drafts.filter(d=>d.id!==del.dataset.deleteDraft);persist();renderDrafts();return;}const load=e.target.closest("[data-load-draft]");if(load){const d=db.drafts.find(x=>x.id===load.dataset.loadDraft);if(d){$("draftSite").value=d.site;$("draftUrl").value=d.url;$("draftTopic").value=d.topic;$("draftPoint").value=d.point;$("draftText").value=d.text;$("draftLink").value=d.target; $("editor").scrollIntoView({behavior:"smooth"});}}});
 $("addLink").addEventListener("click",addLink);$("linkList").addEventListener("click",e=>{const b=e.target.closest("[data-delete-link]");if(b){db.links=db.links.filter(l=>l.id!==b.dataset.deleteLink);persist();renderLinks();}});
 $("exportJson").addEventListener("click",exportJson);$("exportCsv").addEventListener("click",exportCsv);$("importBtn").addEventListener("click",()=>$("importFile").click());$("importFile").addEventListener("change",e=>{if(e.target.files[0])importJson(e.target.files[0]);});
 $("resetData").addEventListener("click",()=>{if(confirm("Bu tarayıcıdaki tüm BoardBlog V3 kayıtları kalıcı olarak silinsin mi? Önce yedek almanı öneririm.")){db={prospects:[],drafts:[],links:[]};persist();renderAll();}});
 $("helpBtn").addEventListener("click",()=>openDialog($("helpDialog")));$("closeHelp").addEventListener("click",()=>$("helpDialog").close());
 $("year").textContent=new Date().getFullYear();
}
load();bind();renderAll();
})();