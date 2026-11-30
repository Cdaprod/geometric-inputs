"use strict";
const $ = id => document.getElementById(id);
const svgNS = "http://www.w3.org/2000/svg";
const online = location.protocol === "http:" || location.protocol === "https:";
let connected=false, catalog = [], loaded = null, draft = null, selected = null, solved = null, dirty = false, drag = null, busy = false;
let layerMap=new Map(),hiddenLayers=new Set();
const clone = x => JSON.parse(JSON.stringify(x));
const emptySource = "0".repeat(64);
const say = (message,error=false) => { $("status").textContent=message; $("status").classList.toggle("error",error); };
function option(value,label) { const o=document.createElement("option"); o.value=value; o.textContent=label; return o; }
function svg(tag,attrs={}) { const el=document.createElementNS(svgNS,tag); for(const [k,v] of Object.entries(attrs)) el.setAttribute(k,String(v)); return el; }
function active() { return draft?.entities.find(e=>e.id===selected); }
function id(prefix) { const used=new Set([...(draft?.entities||[]),...(draft?.constraints||[])].map(e=>e.id)); let i=1; while(used.has(prefix+i))i++; return prefix+i; }
async function api(path,data) {
  const res=await fetch(path,data===undefined?{}:{method:"POST",headers:{"Content-Type":"application/json","X-Workbench":"1"},body:JSON.stringify(data)});
  const result=await res.json();
  if(!res.ok)throw Error(result.error||"Request failed");
  return result;
}
function query(path,values) { return path+"?"+new URLSearchParams(values); }
async function task(fn) { if(busy)return; busy=true; buttons(); try{await fn();}catch(e){say(e.message,true);}finally{busy=false;buttons();} }
function discard() { return !dirty||window.confirm("Discard unsaved changes?"); }
function buttons() {
  const enabled=!!draft&&!busy;
  for(const k of ["line","circle","arc","ellipse","spline","fit","download","apply","addconstraint","units","entity"])$(k).disabled=!enabled;
  $("remove").disabled=!enabled||!selected;
  $("use-solved").disabled=!enabled||!solved;
  $("check").disabled=!enabled||!loaded||loaded.stale||!dirty;
  $("save").disabled=$("check").disabled;
  for(const k of ["workspace","revision","open","new"])$(k).disabled=busy||!catalog.length;
  $("import").disabled=busy;
  $("create").disabled=busy||!connected;
  $("new-name").disabled=busy||!connected;
  $("initial-note").disabled=busy||!connected;
  $("append-note").disabled=busy||!connected||!catalog.length;
  $("journal-entry").disabled=busy||!connected||!catalog.length;
  $("offline-new").disabled=busy;
  for(const field of document.querySelectorAll("#fields input,#raw,#note,#ctype,#refa,#refb,#mode,#distance,#constraints button")) field.disabled=busy||!draft;
}
function updateDraft(message="Draft changed. Verify before saving.") {
  dirty=true; solved=null; $("dirty").textContent="Unsaved draft"; $("validation").textContent="Not checked.";
  $("raw").value=JSON.stringify(draft,null,2);
  say(message); buttons();
}
function setDraft(ir,origin) {
  layerMap.clear();hiddenLayers.clear();$("dxf-edit-tools").hidden=true;
  draft=clone(ir); loaded=origin; selected=draft.entities[0]?.id||null; solved=origin?.solved_geometry||null; dirty=false;
  $("title").textContent=origin?origin.workspace:"Offline draft";
  $("dirty").textContent=origin?.stale?"Historical / stale":"Draft loaded";
  $("note").value=""; $("validation").textContent="Not checked.";
  $("raw").value=JSON.stringify(draft,null,2); $("units").value=draft.units;
  refreshInspector(); fit(); buttons();
  say(origin?.stale?"Historical evidence is stale. View or export only; re-interpret before saving.":origin?"Edit the sketch or create entities. Save requires a correction note.":"Offline draft: edit and download; no repository write access.");
}
function staticPath(name,path) { return [name,...path.split("/")].map(encodeURIComponent).join("/"); }
function blankDraft() { return {schema_version:1,units:"unitless",context_sha256:emptySource,entities:[],constraints:[],unresolved:[]}; }
function currentWorkspace() { return catalog.find(w=>w.name===$("workspace").value); }
async function refreshCatalog(preferred) {
  catalog=(await api("/api/catalog")).workspaces;
  await populateCatalog(preferred);
}
async function populateCatalog(preferred) {
  const select=$("workspace"); select.replaceChildren(...catalog.map(w=>option(w.name,w.name)));
  if(preferred&&catalog.some(w=>w.name===preferred))select.value=preferred;
  await showWorkspace();
}
async function showWorkspace() {
  const w=currentWorkspace();
  $("revision").replaceChildren(); $("references").replaceChildren(); $("outputs").replaceChildren(); $("notes").textContent="";
  $("cad-sources").replaceChildren();$("step-inspections").replaceChildren();
  if(!w)return;
  for(const s of w.cad_sources||[]){const a=document.createElement("a");a.textContent=s.path+([...(w.step_inspections||[]),...(w.dxf_inspections||[])].some(x=>x.source_sha256===s.sha256)?"":" · inspection unavailable");a.href=connected?query("/api/step-source",{workspace:w.name,path:s.path}):staticPath(w.name,s.path);a.download=s.path.split("/").pop();$("cad-sources").append(a);}
  if(!(w.cad_sources||[]).length)$("cad-sources").textContent="No STEP or DXF sources.";
  for(const s of w.step_inspections||[]){const img=document.createElement("img");img.src=connected?query("/api/step-preview",{workspace:w.name,path:s.preview}):staticPath(w.name,s.preview);img.alt="Imported STEP wireframe";img.loading="lazy";const label=document.createElement("span");label.textContent=(w.cad_sources||[]).filter(x=>x.sha256===s.source_sha256).map(x=>x.path).join(", ")+" · "+s.metadata.bounds.size.map(v=>Number(v.toFixed(3))).join(" × ")+" mm · "+s.metadata.topology.solids+" solids";$("step-inspections").append(label,img);}
  for(const s of w.dxf_inspections||[]){const img=document.createElement("img");img.src=connected?query("/api/step-preview",{workspace:w.name,path:s.preview}):staticPath(w.name,s.preview);img.alt="DXF planar preview";img.loading="lazy";const label=document.createElement("span");label.textContent=(w.cad_sources||[]).filter(x=>x.sha256===s.source_sha256).map(x=>x.path).join(", ")+" · "+s.metadata.units+" · "+Object.entries(s.metadata.entity_types).map(([k,v])=>k+": "+v).join(", ")+(s.metadata.draft_available?" · editable draft":" · preview only");$("step-inspections").append(label,img);
    const info=document.createElement("details"), summary=document.createElement("summary");
    summary.textContent="DXF layers and topology";info.append(summary);
    const lines=document.createElement("pre");lines.textContent=JSON.stringify({layers:s.metadata.layers,profile:s.metadata.profile_topology,dimensions:s.metadata.dimensions,blocks:s.metadata.blocks,native_curves:s.metadata.native_curves?.map(x=>({type:x.type,handle:x.handle}))},null,2);info.append(lines);
    if(s.dimensioned){const measured=document.createElement("img");measured.src=connected?query("/api/step-preview",{workspace:w.name,path:s.dimensioned}):staticPath(w.name,s.dimensioned);measured.alt="Measured drawing extents";measured.loading="lazy";info.append(measured);}
    $("step-inspections").append(info);}
  for(const c of w.choices) $("revision").append(option(c.path,c.kind==="proposal"?"Current proposal":c.kind==="dxf"?"DXF import · "+c.path.split("/")[2].slice(0,12):c.kind==="sketch"?"Ink interpretation · "+c.path.split("/")[4].slice(0,8)+" / "+c.path.split("/")[2].slice(0,8):(c.baseline_pointer?"Baseline pointer · ":"Revision · ")+c.path.split("/")[2].slice(0,12)));
  for(const p of w.images) {
    const figure=document.createElement("figure"), img=document.createElement("img"), cap=document.createElement("figcaption");
    img.loading="lazy"; img.alt=p; img.src=connected?query("/api/image",{workspace:w.name,path:p}):staticPath(w.name,p); cap.textContent=p; figure.append(img,cap); $("references").append(figure);
  }
  if(!w.images.length)$("references").textContent="No supported image references.";
  for(const p of (w.outputs||[])) {
    const a=document.createElement("a"); a.href=connected?query("/api/artifact",{workspace:w.name,path:p}):staticPath(w.name,p); a.textContent=p; a.download=p.split("/").pop(); $("outputs").append(a);
  }
  if(!w.outputs?.length)$("outputs").textContent="No generated outputs.";
  if(w.has_notes)$("notes").textContent=connected?(await api(query("/api/notes",{workspace:w.name}))).text:(w.notes??"Journal is not embedded; open the source file directly.");
  if(!connected)for(const p of w.previews||[]){const img=document.createElement("img");img.src=staticPath(w.name,p);img.alt="Committed geometry preview";img.loading="lazy";$("outputs").append(img);}
}
async function openCurrent(blank=false) {
  const w=currentWorkspace(); if(!w||!discard())return;
  if(!blank&&!$("revision").value){say("No IR yet. Create a new sketch.",true);return;}
  if(!connected){
    const choice=w.choices.find(c=>c.path===$("revision").value);
    if(!blank&&!choice?.draft)throw Error("This revision has no embedded draft; download the source file.");
    setDraft(blank?blankDraft():plausible(choice.draft),null);
    if(!blank)setupDXF(w,choice.path);
    $("title").textContent=w.name+" · offline draft";
    say("Static workspace: edit and download a draft. Repository writes and verification require the local service.");return;
  }
  const params={workspace:w.name}; if(!blank)params.path=$("revision").value;
  const result=await api(query("/api/load",params)); setDraft(result.ir,result);
  if(!blank)setupDXF(w,params.path);
}
function visible(e){return !hiddenLayers.has(e.layer||layerMap.get(e.id));}
function setupDXF(w,path){
  const info=(w.dxf_inspections||[]).find(x=>x.draft===path);
  if(!info)return;
  const layerUI=$("dxf-layer-controls"),dimUI=$("dxf-dimension-controls");
  layerUI.replaceChildren();dimUI.replaceChildren();layerMap.clear();hiddenLayers.clear();
  for(const e of info.metadata.entities||[])for(const id of e.ir_ids||[])layerMap.set(id,e.layer);
  for(const layer of [...new Set(layerMap.values())].sort()){
    const label=document.createElement("label"),cb=document.createElement("input");cb.type="checkbox";cb.checked=true;cb.className="layer-toggle";cb.dataset.layer=layer;
    cb.addEventListener("change",()=>{if(cb.checked)hiddenLayers.delete(layer);else hiddenLayers.add(layer);if(active()&&!visible(active()))selected=draft.entities.find(visible)?.id||null;refreshInspector();draw();});
    label.append(cb,document.createTextNode(" "+layer));layerUI.append(label);
  }
  for(const d of info.metadata.dimensions||[]){
    const c=d.distance_candidate;if(!c?.refs)continue;
    const row=document.createElement("div");const desc=document.createElement("p");desc.textContent="DXF "+d.handle+" · "+c.value.toPrecision(6)+" mm";row.append(desc);
    const picks=c.refs.map(refs=>{const s=document.createElement("select");for(const ref of refs)s.append(option(ref.entity+":"+ref.port,ref.entity+" · "+ref.port));row.append(s);return s;});
    const b=document.createElement("button");b.textContent="Use as driving distance";
    b.addEventListener("click",()=>{if(busy||draft.units!=="mm")return;
      if(!confirm("Use the measured DXF annotation as an intentional driving distance?"))return;
      const [a,b]=picks.map(s=>s.value);if(a===b||![a,b].every(v=>draft.entities.some(e=>e.id===v.split(":")[0]))){say("Select existing distinct ports.",true);return;}
      draft.constraints.push({id:id("constraint"),type:"distance",refs:[ref(a),ref(b)],value:c.value,source:emptySource,confidence:1});
      $("note").value+=($("note").value?"\n":"")+"Confirm DXF dimension "+d.handle+" as "+c.value+" mm between "+a+" and "+b+".";
      updateDraft();refreshInspector();draw();
    });row.append(b);dimUI.append(row);
  }
  $("dxf-edit-tools").hidden=false;draw();
}
$("exclude-layers").addEventListener("click",()=>{
  if(!draft||busy||!hiddenLayers.size)return;
  if(!confirm("Remove hidden layer geometry and its constraints from this draft?"))return;
  const keep=draft.entities.filter(visible);if(!keep.length){say("Cannot remove all entities.",true);return;}
  const ids=new Set(keep.map(e=>e.id));draft.entities=keep;draft.constraints=draft.constraints.filter(c=>c.refs.every(r=>ids.has(r.entity)));
  selected=keep[0].id;$("note").value+=($("note").value?"\n":"")+"Exclude imported layers: "+[...hiddenLayers].join(", ")+".";
  updateDraft();refreshInspector();fit();
});
function fit() {
  const points=[];
  for(const e of draft?.entities||[]) {
    if(!visible(e))continue;
    if(e.type==="line")points.push(e.start,e.end);
    else if(["ellipse","spline"].includes(e.type))points.push(...directPoints(e));
    else if(e.type==="circle"||e.type==="arc") {
      const r=e.type==="circle"?e.radius:Math.hypot(e.start[0]-e.center[0],e.start[1]-e.center[1]);
      points.push([e.center[0]-r,e.center[1]-r],[e.center[0]+r,e.center[1]+r]);
    }
  }
  if(!points.length){$("canvas").setAttribute("viewBox","-20 -20 40 40");draw();return;}
  const xs=points.map(p=>p[0]), ys=points.map(p=>-p[1]);
  const minx=Math.min(...xs), maxx=Math.max(...xs), miny=Math.min(...ys), maxy=Math.max(...ys);
  const w=Math.max(maxx-minx,1), h=Math.max(maxy-miny,1), pad=Math.max(w,h)*.18;
  $("canvas").setAttribute("viewBox",[minx-pad,miny-pad,w+2*pad,h+2*pad].join(" "));
  draw();
}
function directPoints(e){
  if(e.type==="ellipse"){
    const [x,y]=e.center,[a,b]=e.major_axis,r=e.ratio;
    return Array.from({length:129},(_,i)=>{const t=e.start_param+e.sweep*i/128,c=Math.cos(t),s=Math.sin(t);return [x+a*c-b*r*s,y+b*c+a*r*s];});
  }
  const p=e.degree,k=e.knots,n=e.control_points.length,w=e.weights;
  return Array.from({length:129},(_,index)=>{
    const t=index/128,u=k[p]+(k[n]-k[p])*t;let span=n-1;
    if(index<128){for(let i=p;i<n;i++)if(k[i]<=u&&u<k[i+1]){span=i;break;}}
    const d=Array.from({length:p+1},(_,j)=>{const i=span-p+j;return [e.control_points[i][0]*w[i],e.control_points[i][1]*w[i],w[i]];});
    for(let r=1;r<=p;r++)for(let j=p;j>=r;j--){const i=span-p+j,den=k[i+p-r+1]-k[i],a=den?(u-k[i])/den:0;d[j]=d[j].map((v,h)=>(1-a)*d[j-1][h]+a*v);}
    return [d[p][0]/d[p][2],d[p][1]/d[p][2]];
  });
}
function shape(e,cls) {
  let el;
  if(e.type==="line")el=svg("line",{x1:e.start[0],y1:-e.start[1],x2:e.end[0],y2:-e.end[1]});
  else if(e.type==="circle")el=svg("circle",{cx:e.center[0],cy:-e.center[1],r:e.radius});
  else if(e.type==="arc"){
    const [x,y]=e.start,[u,v]=e.end,[cx,cy]=e.center;
    const r=Math.hypot(x-cx,y-cy), sweep=(Math.atan2(v-cy,u-cx)-Math.atan2(y-cy,x-cx)+2*Math.PI)%(2*Math.PI);
    el=svg("path",{d:"M "+x+" "+(-y)+" A "+r+" "+r+" 0 "+(sweep>Math.PI?1:0)+" 0 "+u+" "+(-v)});
  }else if(["ellipse","spline"].includes(e.type))el=svg("polyline",{points:directPoints(e).map(p=>p[0]+","+(-p[1])).join(" ")});
  else return null;
  el.setAttribute("class",cls); return el;
}
function draw() {
  $("canvas-empty").hidden=!!draft?.entities.length;
  const canvas=$("canvas"); canvas.replaceChildren();
  const box=canvas.viewBox.baseVal;
  canvas.append(svg("line",{x1:box.x,y1:0,x2:box.x+box.width,y2:0,class:"axis"}),svg("line",{x1:0,y1:box.y,x2:0,y2:box.y+box.height,class:"axis"}));
  for(const e of draft?.entities||[]) {
    if(!visible(e))continue;
    const el=shape(e,"entity-shape"+(e.construction?" construction":"")+(e.id===selected?" selected":"")); if(!el)continue;
    el.addEventListener("pointerdown",event=>{event.stopPropagation();if(busy)return;selected=e.id;refreshInspector();draw();});canvas.append(el);
  }
  for(const e of solved||[]) { if(!visible(e))continue;const el=shape(e,"solved");if(el)canvas.append(el); }
  const e=active(); if(!e||!visible(e))return;
  const radius=Math.max(box.width,box.height)*.009;
  for(const port of ["start","end","center"])if(e[port]){
    const h=svg("circle",{cx:e[port][0],cy:-e[port][1],r:radius,class:"handle","data-port":port});
    h.addEventListener("pointerdown",event=>{event.stopPropagation();if(busy)return;drag={entity:e.id,port,pointer:event.pointerId};canvas.setPointerCapture(event.pointerId);});canvas.append(h);
  }
}
function pointer(event) {
  const ctm=$("canvas").getScreenCTM(); if(!ctm)return null;
  const p=new DOMPoint(event.clientX,event.clientY).matrixTransform(ctm.inverse());
  return [Number(p.x.toFixed(5)),Number((-p.y).toFixed(5))];
}
$("canvas").addEventListener("pointermove",event=>{
  if(!drag||event.pointerId!==drag.pointer)return;
  const e=draft.entities.find(e=>e.id===drag.entity), p=pointer(event);if(!e||!p)return;
  if(p.some(v=>!Number.isFinite(v)||Math.abs(v)>1000000))return;
  if(drag.port==="center"&&e.type==="arc"){
    const delta=p.map((v,i)=>v-e.center[i]);for(const k of ["start","end"])e[k]=e[k].map((v,i)=>v+delta[i]);
  }
  e[drag.port]=p;updateDraft();refreshFields();draw();
});
for(const ev of ["pointerup","pointercancel","lostpointercapture"])$("canvas").addEventListener(ev,()=>{drag=null;});
function refreshFields() {
  const fields=$("fields"); fields.replaceChildren(); const e=active(); if(!e)return;
  const label=document.createElement("label"),layer=document.createElement("input");label.textContent="Layer";layer.value=e.layer||"0";layer.maxLength=255;layer.addEventListener("change",()=>{e.layer=layer.value.trim()||"0";layerMap.set(e.id,e.layer);updateDraft();draw();});label.append(layer);fields.append(label);
  const cl=document.createElement("label"),cb=document.createElement("input");cb.type="checkbox";cb.checked=!!e.construction;cb.addEventListener("change",()=>{e.construction=cb.checked;updateDraft();draw();});cl.append(cb,document.createTextNode(" Construction geometry"));fields.append(cl);
  if(e.type==="spline"){const p=document.createElement("p");p.textContent="Edit control points, knots and weights in Advanced IR editing.";fields.append(p);}
  for(const k of ["start","end","center","radius","major_axis","ratio","start_param","sweep","confidence"])if(k in e){
    const row=document.createElement("div");row.className="field-row"; const values=Array.isArray(e[k])?e[k]:[e[k]];
    values.forEach((v,i)=>{
      const label=document.createElement("label");label.textContent=k+(values.length===2?(i===0?" X":" Y"):"");
      const input=document.createElement("input");input.type="number";input.step="any";input.value=v;
      input.addEventListener("change",()=>{
        const n=input.valueAsNumber;if(!Number.isFinite(n)){input.value=v;return;}
        if(values.length===2)e[k][i]=n;else e[k]=n;
        updateDraft();draw();
      });label.append(input);row.append(label);
    });fields.append(row);
  }
}
function refreshInspector() {
  $("entity").replaceChildren(...(draft?.entities||[]).filter(visible).map(e=>option(e.id,e.id+" · "+e.type)));
  if(selected)$("entity").value=selected;
  refreshFields();
  const refs=[];
  for(const e of draft?.entities||[]){
    if(["ellipse","spline"].includes(e.type)){for(const p of e.type==="ellipse"?["center","start","end"]:["start","end"])refs.push([e.id+":"+p,e.id+" · "+p]);continue;}
    refs.push([e.id,e.id+" (whole entity)"]);
    for(const p of ["start","end","center"])if(e[p])refs.push([e.id+":"+p,e.id+" · "+p]);
  }
  for(const k of ["refa","refb"]){const s=$(k),old=s.value;s.replaceChildren(...refs.map(([v,t])=>option(v,t)));if(refs.some(x=>x[0]===old))s.value=old;}
  $("constraints").replaceChildren();
  for(const c of draft?.constraints||[]){
    const row=document.createElement("div");row.className="constraint";const name=document.createElement("span");
    name.textContent=c.type+" · "+c.refs.map(r=>r.entity+(r.port?":"+r.port:"")).join(", ")+(c.value?" = "+c.value:"");
    const b=document.createElement("button");b.textContent="×";b.setAttribute("aria-label","Remove "+c.id);
    b.addEventListener("click",()=>{draft.constraints=draft.constraints.filter(x=>x.id!==c.id);updateDraft();refreshInspector();draw();});row.append(name,b);$("constraints").append(row);
  }
  buttons();
}
function addEntity(type){
  if(!draft)return; const b=$("canvas").viewBox.baseVal,x=b.x+b.width*.5,y=-(b.y+b.height*.5),r=Math.max(1,Math.min(b.width,b.height)*.12);
  const e={id:id(type),type,confidence:1,source:emptySource};
  if(type==="line"){e.start=[x-r,y];e.end=[x+r,y];}
  else if(type==="circle"){e.center=[x,y];e.radius=r;}
  else if(type==="ellipse"){e.center=[x,y];e.major_axis=[r,0];e.ratio=.5;e.start_param=0;e.sweep=2*Math.PI;}
  else if(type==="spline"){e.degree=2;e.control_points=[[x-r,y],[x,y+r],[x+r,y]];e.knots=[0,0,0,1,1,1];e.weights=[1,1,1];}
  else{e.center=[x,y];e.start=[x+r,y];e.end=[x,y+r];}
  draft.entities.push(e);selected=e.id;updateDraft();refreshInspector();fit();
}
function ref(value){const [entity,port]=value.split(":");return port?{entity,port}:{entity};}
function addConstraint(){
  const type=$("ctype").value,a=$("refa").value,b=$("refb").value;
  if(!a){say("Create an entity first.",true);return;}
  const refs=[ref(a)];if(!["horizontal","vertical","radius"].includes(type)){if(!b||a===b){say("Select two distinct references.",true);return;}refs.push(ref(b));}
  const c={id:id("constraint"),type,refs,confidence:1,source:emptySource};
  if(["distance","radius","angle"].includes(type)){const n=$("distance").valueAsNumber;if(!Number.isFinite(n)||n<=0){say("Enter a positive distance.",true);return;}c.value=n;}
  if(type==="tangent")c.mode=$("mode").value;
  draft.constraints.push(c);updateDraft();refreshInspector();draw();
}
function plausible(ir){
  if(!ir||ir.schema_version!==1||!["mm","unitless"].includes(ir.units)||!Array.isArray(ir.entities)||!Array.isArray(ir.constraints)||!Array.isArray(ir.unresolved)||ir.entities.length>32||ir.constraints.length>96)throw Error("Expected a Geometry IR v1 draft.");
  const point=p=>Array.isArray(p)&&p.length===2&&p.every(v=>Number.isFinite(v)&&Math.abs(v)<=1000000);
  for(const e of ir.entities){
    if(!e||typeof e.id!=="string"||!["line","circle","arc","ellipse","spline"].includes(e.type))throw Error("Unsupported entity.");
    if(e.type==="ellipse"&&(!point(e.center)||!point(e.major_axis)||!Number.isFinite(e.ratio)||e.ratio<=0||e.ratio>1||!Number.isFinite(e.start_param)||e.start_param<0||e.start_param>=2*Math.PI||!Number.isFinite(e.sweep)||e.sweep<=0||e.sweep>2*Math.PI))throw Error("Malformed ellipse.");
    if(e.type==="spline"&&(!Number.isInteger(e.degree)||e.degree<1||e.degree>11||!Array.isArray(e.control_points)||e.control_points.length<=e.degree||e.control_points.length>128||!e.control_points.every(point)||!Array.isArray(e.weights)||e.weights.length!==e.control_points.length||!e.weights.every(x=>Number.isFinite(x)&&x>0)||!Array.isArray(e.knots)||e.knots.length!==e.control_points.length+e.degree+1||!e.knots.every((x,i)=>Number.isFinite(x)&&(!i||x>=e.knots[i-1]))||e.knots[e.degree]>=e.knots[e.control_points.length]))throw Error("Malformed spline.");
    if(e.type==="line"&&(!point(e.start)||!point(e.end))||e.type==="circle"&&(!point(e.center)||!Number.isFinite(e.radius)||e.radius<=0)||e.type==="arc"&&(!point(e.center)||!point(e.start)||!point(e.end)))throw Error("Malformed geometry coordinates.");
  }
  for(const c of ir.constraints)if(!c||typeof c.id!=="string"||!Array.isArray(c.refs)||!c.refs.every(r=>r&&typeof r.entity==="string"))throw Error("Malformed constraint.");
  return ir;
}
function request(){return {...loaded,ir:draft,note:$("note").value};}
function showResult(r){solved=r.solved_geometry||null;$("validation").textContent=JSON.stringify({status:r.status,dof:r.dof,errors:r.errors,conflicts:r.conflicts,redundant_constraints:r.redundant_constraints,backend:r.backend},null,2);draw();buttons();}
$("workspace").addEventListener("change",()=>task(showWorkspace));
$("new-name").addEventListener("input",()=>{$("new-name").value=$("new-name").value.toUpperCase();});
$("create").addEventListener("click",()=>task(async()=>{
  const name=$("new-name").value;
  if(!/^[A-Z]+$/.test(name))throw Error("Use uppercase letters only, without spaces or separators.");
  if(!discard())return;
  const r=await api("/api/create",{workspace:name,note:$("initial-note").value});
  await refreshCatalog(name);setDraft(r.loaded.ir,r.loaded);
  $("new-name").value="";$("initial-note").value="";$("create-tools").open=false;
  say("Created "+name+"/input.md. Start a sketch or commit the notes alone.");
}));
$("append-note").addEventListener("click",()=>task(async()=>{
  const w=currentWorkspace();if(!w||!discard())return;
  await api("/api/append-note",{workspace:w.name,context_sha256:w.context_sha256,note:$("journal-entry").value});
  $("journal-entry").value="";
  await refreshCatalog(w.name);
  if(loaded?.workspace===w.name){
    const params={workspace:w.name};if(loaded.path)params.path=loaded.path;
    const next=await api(query("/api/load",params));setDraft(next.ir,next);
  }
  say("Journal appended. Existing proposals may now be stale; prior output is unchanged.");
}));
$("offline-new").addEventListener("click",()=>{if(discard())setDraft({schema_version:1,units:"unitless",context_sha256:emptySource,entities:[],constraints:[],unresolved:[]},null);});
$("open").addEventListener("click",()=>task(()=>openCurrent(false)));
$("new").addEventListener("click",()=>task(()=>openCurrent(true)));
for(const type of ["line","circle","arc","ellipse","spline"])$(type).addEventListener("click",()=>addEntity(type));
$("fit").addEventListener("click",fit);
$("use-solved").addEventListener("click",()=>{if(!solved)return;draft.entities=clone(solved);selected=draft.entities[0]?.id||null;updateDraft("Solver coordinates copied into the editable proposal. Review before saving.");refreshInspector();fit();});
$("entity").addEventListener("change",()=>{selected=$("entity").value;refreshFields();draw();});
$("units").addEventListener("change",()=>{draft.units=$("units").value;updateDraft("Units changed. Supply actual dimensional evidence before metric use.");});
$("remove").addEventListener("click",()=>{if(!active())return;draft.entities=draft.entities.filter(e=>e.id!==selected);draft.constraints=draft.constraints.filter(c=>!c.refs.some(r=>r.entity===selected));selected=draft.entities[0]?.id||null;updateDraft();refreshInspector();draw();});
$("addconstraint").addEventListener("click",addConstraint);
$("apply").addEventListener("click",()=>{try{draft=plausible(JSON.parse($("raw").value));selected=draft.entities[0]?.id||null;$("units").value=draft.units;updateDraft();refreshInspector();fit();}catch(e){say(e.message,true);}});
$("import").addEventListener("change",()=>task(async()=>{const file=$("import").files[0];if(!file||!discard())return;if(file.size>256000)throw Error("IR too large.");setDraft(plausible(JSON.parse(await file.text())),null);}));
$("download").addEventListener("click",()=>{const url=URL.createObjectURL(new Blob([JSON.stringify(draft,null,2)+"\n"],{type:"application/json"}));const a=document.createElement("a");a.href=url;a.download="geometry.draft.json";a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);});
$("check").addEventListener("click",()=>task(async()=>{const r=await api("/api/check",request());showResult(r.validation);say("Verification: "+r.validation.status+". This is not acceptance.");}));
$("save").addEventListener("click",()=>task(async()=>{const r=await api("/api/save",request());setDraft(r.loaded.ir,r.loaded);showResult(r.validation);await refreshCatalog(r.loaded.workspace);$("revision").value="geometry.ir.json";say("Saved source proposal and edit evidence. Review git diff, then commit both files.");}));
window.addEventListener("beforeunload",e=>{if(dirty){e.preventDefault();e.returnValue="";}});
buttons();draw();
async function staticMode(label) {
  connected=false;
  catalog=globalThis.GEOMETRIC_CATALOG?.workspaces||[];
  await populateCatalog();
  $("connection").textContent=label;
  $("offline-tools").open=true;
  if(!draft)setDraft(blankDraft(),null);
  say(catalog.length?"Static catalog loaded. Browse workspaces or sketch immediately; export drafts to commit manually.":"Offline sketch ready. Start drawing or import an IR; repository saving requires the local service.");
}
if(online)task(async()=>{
  try{
    connected=true;await refreshCatalog();
    $("connection").textContent="Local workbench";
    if(!catalog.length)$("create-tools").open=true;
    if(catalog.length) await openCurrent(!$("revision").value);
    else setDraft(blankDraft(),null);
    say("Ready to explore. Add a curve, draw freehand, or choose a workspace.");
  }catch(e){await staticMode("Offline / static");}
});
else task(()=>staticMode("Offline / file"));


// View controls only affect the viewport. Geometry remains in its original coordinates.
function viewMode(mode){
  document.body.dataset.mode=mode;
  for(const button of document.querySelectorAll(".workflow-tabs button"))button.setAttribute("aria-pressed",String(button.dataset.mode===mode));
  if(mode==="freehand"){
    $("ink-tools").open=true;
    if(!$("ink-target").value)$("ink-target").value=$("workspace").value;
  }
  if(mode==="review")$("note").focus();
}
for(const button of document.querySelectorAll(".workflow-tabs button"))button.addEventListener("click",()=>viewMode(button.dataset.mode));
$("start-line").addEventListener("click",()=>{if(!draft)setDraft(blankDraft(),null);addEntity("line");});
$("start-freehand").addEventListener("click",()=>viewMode("freehand"));
$("focus-view").addEventListener("click",()=>{
  const on=document.body.classList.toggle("focus-mode");
  $("focus-view").setAttribute("aria-pressed",String(on));
  $("focus-view").textContent=on?"Exit focus":"Focus view";
});
$("toggle-grid").addEventListener("click",()=>{
  const hidden=document.body.classList.toggle("no-grid");
  $("toggle-grid").setAttribute("aria-pressed",String(!hidden));
});
function zoomView(factor,anchor){
  const box=$("canvas").viewBox.baseVal;
  const width=box.width*factor,height=box.height*factor;
  if(width<.001||width>1e8)return;
  const x=anchor?.x??box.x+box.width/2,y=anchor?.y??box.y+box.height/2;
  $("canvas").setAttribute("viewBox",[x+(box.x-x)*factor,y+(box.y-y)*factor,width,height].join(" "));
}
$("zoom-in").addEventListener("click",()=>zoomView(.8));
$("zoom-out").addEventListener("click",()=>zoomView(1.25));
$("reset-view").addEventListener("click",fit);
$("canvas").addEventListener("wheel",event=>{
  event.preventDefault();
  const point=new DOMPoint(event.clientX,event.clientY).matrixTransform($("canvas").getScreenCTM().inverse());
  zoomView(event.deltaY>0?1.1:1/1.1,point);
},{passive:false});
let panView=null;
$("canvas").addEventListener("pointerdown",event=>{
  if(!event.shiftKey&&event.button!==1)return;
  event.preventDefault();event.stopImmediatePropagation();
  const box=$("canvas").viewBox.baseVal;
  panView={pointer:event.pointerId,x:event.clientX,y:event.clientY,box:[box.x,box.y,box.width,box.height]};
  $("canvas").setPointerCapture(event.pointerId);
},true);
$("canvas").addEventListener("pointermove",event=>{
  if(!panView||event.pointerId!==panView.pointer)return;
  const matrix=$("canvas").getScreenCTM(),[x,y,w,h]=panView.box;
  $("canvas").setAttribute("viewBox",[x-(event.clientX-panView.x)/matrix.a,y-(event.clientY-panView.y)/matrix.d,w,h].join(" "));
});
for(const type of ["pointerup","pointercancel","lostpointercapture"])$("canvas").addEventListener(type,()=>{panView=null;});
