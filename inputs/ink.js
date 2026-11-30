"use strict";
// Independent drawing surface: raw finger strokes are source evidence, not solved CAD.
(() => {
  if(matchMedia("(min-width: 651px)").matches)$("ink-tools").open=false;
  const pad=$("ink-pad"), NS="http://www.w3.org/2000/svg";
  let strokes=[], activeInk=null, stage="freehand";
  const msg=(s)=>{$("ink-status").textContent=s;};
  function target(){return $("ink-target").value.trim().toUpperCase();}
  function validTarget(){const n=target();if(!/^[A-Z]+$/.test(n))throw Error("Use an uppercase workspace name.");return n;}
  function render(){
    pad.replaceChildren();
    for(const s of strokes){
      const line=document.createElementNS(NS,"polyline");
      line.setAttribute("points",s.map(p=>p.join(",")).join(" "));
      line.setAttribute("class","ink-stroke");pad.append(line);
    }
    $("ink-undo").disabled=!strokes.length;
    $("ink-clear").disabled=!strokes.length;
    $("ink-export").disabled=!strokes.some(s=>s.length>1);
    $("ink-save").disabled=!connected||!strokes.some(s=>s.length>1);
  }
  function point(e){
    const p=new DOMPoint(e.clientX,e.clientY).matrixTransform(pad.getScreenCTM().inverse());
    return [Math.round(Math.max(0,Math.min(1000,p.x))),Math.round(Math.max(0,Math.min(600,p.y)))];
  }
  pad.addEventListener("pointerdown",e=>{
    if(activeInk!==null||strokes.length>=128||strokes.reduce((n,s)=>n+s.length,0)>=8000)return;
    e.preventDefault(); stage="freehand"; activeInk=e.pointerId;
    strokes.push([point(e)]);pad.setPointerCapture(e.pointerId);render();
  });
  pad.addEventListener("pointermove",e=>{
    if(e.pointerId!==activeInk)return;
    const s=strokes[strokes.length-1];
    const samples=e.getCoalescedEvents?.();
    for(const sample of (samples?.length?samples:[e])){
      if(strokes.reduce((n,x)=>n+x.length,0)>=8000)break;
      const p=point(sample), last=s[s.length-1];
      if(p[0]!==last[0]||p[1]!==last[1])s.push(p);
    }
    render();
  });
  function end(e){if(e.pointerId!==activeInk)return;activeInk=null;if(strokes.at(-1)?.length<2)strokes.pop();render();}
  for(const ev of ["pointerup","pointercancel","lostpointercapture"])pad.addEventListener(ev,end);
  $("ink-undo").addEventListener("click",()=>{strokes.pop();render();});
  $("ink-clear").addEventListener("click",()=>{if(strokes.length&&confirm("Clear the unsaved ink sketch?")){strokes=[];stage="freehand";render();}});
  $("ink-from-draft").addEventListener("click",()=>{
    try{
      if(!draft?.entities.length)throw Error("Create geometry in the CAD canvas first.");
      if(strokes.length&&!confirm("Replace the current unsaved ink sketch with a sampled draft?"))return;
      const paths=[];
      for(const e of draft.entities){
        if(["ellipse","spline"].includes(e.type))paths.push(directPoints(e));
        else if(e.type==="line")paths.push([e.start,e.end]);
        else{
          const c=e.center,r=e.type==="circle"?e.radius:Math.hypot(e.start[0]-c[0],e.start[1]-c[1]);
          const a=e.type==="circle"?0:Math.atan2(e.start[1]-c[1],e.start[0]-c[0]);
          const b=e.type==="circle"?2*Math.PI:(Math.atan2(e.end[1]-c[1],e.end[0]-c[0])-a+2*Math.PI)%(2*Math.PI);
          paths.push(Array.from({length:65},(_,i)=>[c[0]+r*Math.cos(a+b*i/64),c[1]+r*Math.sin(a+b*i/64)]));
        }
      }
      const points=paths.flat(),xs=points.map(p=>p[0]),ys=points.map(p=>p[1]);
      const x=Math.min(...xs),y=Math.min(...ys),w=Math.max(...xs)-x,h=Math.max(...ys)-y;
      const s=Math.min(900/Math.max(w,1e-9),500/Math.max(h,1e-9));
      strokes=paths.map(path=>path.map(p=>[Math.round(500+(p[0]-x-w/2)*s),Math.round(300-(p[1]-y-h/2)*s)]));
      stage="drafted";render();msg("Sampled the CAD draft as a unitless visual reference. Original IR remains separate.");
    }catch(e){msg(e.message);}
  });
  function doc(){
    const filtered=strokes.filter(s=>new Set(s.map(p=>p.join(","))).size>1);
    if(!filtered.length)throw Error("Draw at least one stroke.");
    return {schema_version:1,stage,note:$("ink-note").value,strokes:filtered};
  }
  function svgText(d){return '<svg xmlns="http://www.w3.org/2000/svg" width="1000" height="600" viewBox="0 0 1000 600">\n<rect width="1000" height="600" fill="white"/>\n<g fill="none" stroke="#142832" stroke-width="3" stroke-linecap="round" stroke-linejoin="round">\n'+d.strokes.map(s=>'<polyline points="'+s.map(p=>p.join(",")).join(" ")+'"/>').join("\n")+'\n</g>\n</svg>\n';}
  // Small dependency-free ZIP (store method, UTF-8 names, CRC32).
  const enc=new TextEncoder();
  function crc(bytes){let c=0xffffffff;for(const b of bytes){c^=b;for(let j=0;j<8;j++)c=(c>>>1)^((c&1)?0xedb88320:0);}return (c^0xffffffff)>>>0;}
  function zip(files){
    const parts=[], central=[];let offset=0, length=0;
    for(const [path,data] of files){
      const n=enc.encode(path),b=enc.encode(data),sum=crc(b);
      const a=new Uint8Array(30),v=new DataView(a.buffer);
      v.setUint32(0,0x04034b50,true);v.setUint16(4,20,true);v.setUint16(6,0x800,true);v.setUint16(12,33,true);v.setUint32(14,sum,true);v.setUint32(18,b.length,true);v.setUint32(22,b.length,true);v.setUint16(26,n.length,true);
      const h=new Uint8Array(46),z=new DataView(h.buffer);
      z.setUint32(0,0x02014b50,true);z.setUint16(4,20,true);z.setUint16(6,20,true);z.setUint16(8,0x800,true);z.setUint16(14,33,true);z.setUint32(16,sum,true);z.setUint32(20,b.length,true);z.setUint32(24,b.length,true);z.setUint16(28,n.length,true);z.setUint32(42,offset,true);
      parts.push(a,n,b);central.push(h,n);offset+=a.length+n.length+b.length;length+=h.length+n.length;
    }
    const e=new Uint8Array(22),v=new DataView(e.buffer);v.setUint32(0,0x06054b50,true);v.setUint16(8,files.length,true);v.setUint16(10,files.length,true);v.setUint32(12,length,true);v.setUint32(16,offset,true);
    return new Blob([...parts,...central,e],{type:"application/zip"});
  }
  function download(blob,name){const url=URL.createObjectURL(blob),a=document.createElement("a");a.href=url;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(url),30000);}
  $("ink-export").addEventListener("click",()=>{
    try{
      const name=validTarget(),d=doc(),existing=catalog.some(w=>w.name===name);
      const token=Date.now().toString(36)+"-"+Math.random().toString(36).slice(2,10),p="inputs/"+name+"/",stem="sketch-"+token;
      const files=[[p+stem+".ink.json",JSON.stringify(d)+"\n"],[p+stem+".svg",svgText(d)]];
      // Never export a replacement journal for an existing workspace.
      if(!existing&&$("ink-new-notes").value.trim())files.push([p+"input.md","# "+name+"\n\n"+$("ink-new-notes").value.trim()+"\n"]);
      download(zip(files),name+"-"+stem+".zip");msg("Exported source ZIP. Extract into the repository; review and commit the files.");
    }catch(e){msg(e.message);}
  });
  $("ink-save").addEventListener("click",()=>task(async()=>{
    try{
      const name=validTarget(),result=await api("/api/ink",{workspace:name,ink:doc(),initial_note:$("ink-new-notes").value});
      await refreshCatalog(name);msg("Saved source: "+result.saved.join(", ")+". Commit when ready.");
    }catch(e){msg(e.message);}
  }));
  $("workspace").addEventListener("change",()=>{$("ink-target").value=$("workspace").value;});
  // The main workbench starts asynchronously; follow selection once ready.
  const observer=new MutationObserver(()=>{if(!$("ink-target").value&&$("workspace").value)$("ink-target").value=$("workspace").value;render();});
  observer.observe($("connection"),{childList:true,subtree:true});
  render();
})();
