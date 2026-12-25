const esc=escapeHtml, output=$("#report"),reader=$("#reader")
function addDoc(key="",expiry=""){
 const box=document.createElement("div")
 box.className="docrow"
 box.innerHTML='<input aria-label="材料名称" list="doc-options" required maxlength="40" placeholder="食品经营许可证"><input type="date" aria-label="到期日"><button type="button" aria-label="删除材料">×</button><small></small>'
 const [k,d]=box.querySelectorAll("input")
 k.value=key;d.value=expiry
 d.onchange=()=>{let days=d.value?Math.round((Date.parse(d.value)-Date.parse(new Date().toLocaleDateString("sv-SE")))/86400000):null
 box.querySelector("small").textContent=days===null?"":days<0?"已过期":days<=30?"还有 "+days+" 天到期":""}
 d.onchange();box.querySelector("button").onclick=()=>box.remove();$("#docs").append(box)
}
const registered=Object.entries(JSON.parse($("#existing").textContent))
registered.forEach(([k,v])=>addDoc(k,v))
$("#add").onclick=()=>addDoc()
$("#company").onsubmit=async e=>{
 e.preventDefault()
 const profile=Object.fromEntries(new FormData(e.target)),docs=Object.create(null)
 for(let box of document.querySelectorAll(".docrow")){
  let [k,d]=box.querySelectorAll("input")
  if(!k.value.trim()||k.value.trim() in docs){$("#saved").textContent="请检查重复或空白名称";return}
  docs[k.value.trim()]=d.value
 }
 try{await api("/api/profile",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({...profile,docs})})
 $("#saved").textContent="已保存。重新读标可刷新材料核对结果。"}catch(e){$("#saved").textContent=e.message}
}
function show(r){
 let html='<div class="settings-block"><h2>读标报告</h2><p>'+esc(r.notes)+'</p><p>未识别的条款仍需人工查阅。登记记录不代表资格审查通过。</p>'
 for(let [key,label] of Object.entries({file:"获取文件 / 报名截止",bid:"投标 / 响应截止",open:"开标 / 开启时间"})){
  let hits=r.dates[key], values=[...new Set(hits.map(x=>x[0]))]
  html+='<details open><summary>'+label+'　<strong>'+esc(values.length>1?"日期冲突，请复核":values[0]||"待确认")+'</strong></summary>'+hits.slice(0,8).map(([v,p,q])=>'<p>'+esc(p)+' · '+esc(q)+'</p>').join("")+'</details>'
 }
 if(r.ai)html+='<h3>模型解读 · 仅供核对节选</h3><div style="white-space:pre-wrap">'+esc(r.ai)+'</div>'
 html+='<h3>材料与商务条款</h3>'
 if(!r.cards.length)html+='<p>未找到相关条款，请核对原文件。</p>'
 for(let c of r.cards)html+='<details open><summary>'+esc(c.name)+'　<span class="tag amber">'+esc(c.state||"查看原文")+'</span></summary>'+c.quotes.map(([p,q])=>'<p><b>'+esc(p)+'</b>　'+esc(q)+'</p>').join("")+'</details>'
 output.innerHTML=html+'</div>'
}
async function run(fd){
 let btn=reader.querySelector("button");btn.disabled=true;output.textContent="正在读取，请稍候…"
 try{let r=await fetch("/api/review",{method:"POST",body:fd});if(r.status===413)throw Error("附件过大，请拆分文件。")
 let data=await r.json();if(!r.ok)throw Error(data.error||"请重新登录");show(data)}
 catch(e){output.textContent=e.message}finally{btn.disabled=false}
}
reader.onsubmit=e=>{e.preventDefault();run(new FormData(reader))}
$("#demo").onclick=()=>{reader.reset();reader.elements.body.value="【模拟示例】某县机关食材采购。获取文件时间：2027年1月3日至2027年1月11日17:00。提交投标文件截止时间：2027年1月12日09:00。开标时间：2027年1月12日10:00。资格要求：提供营业执照、食品经营许可证。冷链配送，结算周期30天。";reader.requestSubmit()}
let id=new URLSearchParams(location.search).get("item")
if(id){let fd=new FormData();fd.set("item",id);run(fd)}
