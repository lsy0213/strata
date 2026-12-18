import {useEffect,useState} from "react"
import "./styles/base.css"
import "./styles/extraction.css"

type Row={id:number,loc:string,raw:string,state:string,kind:string,issue:string}
type Entity={id:number,loc:string,raw:string,xy:number[],radius?:number,points?:number[][],angle?:number}
type Item=Row & {k:string,mine:string,sha:string,version:string,algorithm:string,value:string,scene?:Entity[],review?:{corrected:string,note:string,reviewer:string},
 meta:{box?:number[],row?:string[],col?:number,header?:string[],confidence?:number,hole?:string,xy?:number[],layer?:string}}
type Page={files:string[],kinds:string[],rows:Row[],total:number,versions:{version:string,algorithm:string}[],version:string}
const api="/api/extract"
async function get(url:string,opts?:RequestInit){
 const r=await fetch(url,opts)
 if(!r.ok)throw Error((await r.json()).detail||"请求失败")
 return r.json()
}

function Drawing({item,pick}:{item:Item,pick:(id:number)=>void}){
 const [zoom,scale]=useState(1)
 const [cx,cy]=item.meta.xy!
 const scene=item.scene!
 const radius=Math.max(.1,...scene.map(({xy:[x,y]})=>Math.hypot(x-cx,y-cy)))
 const ratio=175/radius*zoom
 const X=(x:number)=>260+(x-cx)*ratio,Y=(y:number)=>200-(y-cy)*ratio
 return <>
  <div className="mine-flex"><b>DXF · 局部实体</b><label>缩放 <input type="range" min=".5" max="8" step=".25" value={zoom} onChange={e=>scale(+e.target.value)}/></label></div>
  <svg className="drawing" viewBox="0 0 520 400" aria-label="点选实体核对句柄">
    {scene.slice().reverse().map(({xy:[x,y],id,raw,loc,points,radius:r,angle})=>
     <g key={id} role="button" tabIndex={0} aria-label={loc} onClick={()=>pick(id)} onKeyDown={e=>{if(e.key==="Enter")pick(id)}} className={id===item.id?"active":""}>
      <title>{loc} · {raw}</title>
      {points?<polyline points={points.map(([a,b])=>X(a)+","+Y(b)).join(" ")} fill="none" stroke="currentColor" strokeWidth="2"/>:
       r?<circle cx={X(x)} cy={Y(y)} r={r*ratio} stroke="currentColor" fill="none"/>:
       <text transform={"translate("+X(x)+" "+Y(y)+") rotate("+ -(angle||0)+")"} fontSize="10" fill="currentColor">{raw.slice(0,20)}</text>}
      <circle cx={X(x)} cy={Y(y)} r={id===item.id?5:2.5} fill="currentColor"/>
     </g>)}
  </svg>
  <small>显示最近 55 个候选的插入点、圆和折线。橙色为当前实体，弧段用弦线示意，不用于量距或认定孔位。</small>
 </>
}

function Evidence({item,pick}:{item:Item,pick:(id:number)=>void}){
 const m=item.meta
 return <section className="mine-panel">
   <h3>来源 · {item.k} / {item.loc}</h3>
   {item.scene?<Drawing item={item} pick={pick}/>:m.box?
    <><img src={api+"/"+item.id+"/image"} alt="原图切片，红框标记识别位置"/><p>{m.hole} · 识别置信度 {((m.confidence||0)*100).toFixed(1)}% · 像素框 {m.box.join(", ")}</p></>:
    m.row?<div className="cells">{m.row.map((v,i)=><div key={i} className={i+1===m.col?"chosen":""}><small>第 {i+1} 列</small>　{v||"空"}</div>)}</div>:<blockquote>{item.raw}</blockquote>}
   <details><summary>来源版本和定位数据</summary><p>SHA-256 · {item.sha}</p><pre>{JSON.stringify(m,null,2)}</pre></details>
  </section>
}

function Form({item,refresh}:{item:Item,refresh:()=>void}){
 const layer=item.kind==="分层"
 const value=layer?JSON.parse(item.value):{}
 const [depth,setD]=useState(String(value.depth??"")),[thick,setT]=useState(String(value.thickness??""))
 const [note,setNote]=useState(""),[checked,setCheck]=useState(false),[error,setError]=useState(""),[busy,setBusy]=useState(false)
 const blocked=!layer&&(!!item.issue||!!item.scene)
 async function decide(accept:boolean){
  setBusy(true)
  try{
   await get(api+"/"+item.id,{method:"POST",headers:{"Content-Type":"application/json"},
     body:JSON.stringify({accept,checked,note,value:layer?JSON.stringify({depth,thickness:thick}):item.raw})})
   refresh()
  }catch(e){setError(String(e))}finally{setBusy(false)}
 }
 return <section className="mine-panel">
   <small>{item.mine} · {item.kind} · {item.state} · {item.algorithm}</small>
   <h3>{item.issue||"核对原始读数"}</h3>
   <pre>{item.raw}</pre>
   {item.review?<><b>{item.review.reviewer}</b><p>{item.review.note}</p><pre>{item.review.corrected}</pre></>:
   <>{layer&&<div className="learn-row"><label>累深 m <input value={depth} onChange={e=>setD(e.target.value)}/></label><label>层厚 m <input value={thick} onChange={e=>setT(e.target.value)}/></label></div>}
   <p>{blocked?"几何关联或关键争议尚待核定，可退回。":layer?"从 L1 顺序采纳。累深差必须与层厚一致，容差 0.01 m。":"文字和台账仅可按原值采纳。"}</p>
   <textarea placeholder="复核依据或退回原因" value={note} maxLength={600} onChange={e=>setNote(e.target.value)}/>
   <label><input type="checkbox" checked={checked} onChange={e=>setCheck(e.target.checked)}/> 我已回查证据，确认此次决定将写入本机记录</label>
   <div className="learn-row">{[false,true].map(a=><button key={String(a)} className={"btn"+(a?" primary":"")} disabled={!checked||note.trim().length<2||busy||(a&&blocked)} onClick={()=>decide(a)}>{a?"采纳入库":"退回复查"}</button>)}</div>
   <p role="alert">{error}</p></>}
 </section>
}

export default function Extraction(){
 const [k,file]=useState("IMG01"),[kind,filter]=useState(""),[state,status]=useState("待复核"),[q,search]=useState("")
 const [version,setVersion]=useState("")
 const [offset,move]=useState(0),[id,pick]=useState(0),[rev,refresh]=useState(0)
 const [page,list]=useState<Page>(),[item,show]=useState<Item>(),[error,say]=useState("")
 useEffect(()=>{
  let active=true
  say("");show(undefined);list(undefined);pick(0)
  get(api+"?"+new URLSearchParams({k,kind,state,q,version,offset:String(offset)})).then(data=>{
   if(active){list(data);pick(data.rows[0]?.id||0)}
  }).catch(e=>{if(active)say(String(e))})
  return ()=>{active=false}
 },[k,kind,state,q,version,offset,rev])
 useEffect(()=>{
  let active=true
  show(undefined)
  if(id)get(api+"/"+id).then(x=>{if(active)show(x)}).catch(e=>{if(active)say(String(e))})
  return ()=>{active=false}
 },[id])
 return <div className="page"><div className="learn mine-course extract">
  <header className="brand"><span>STRATA</span><small>地质资料智能工作台</small></header>
  <h1>资料复核工作台</h1>
  <p>本机开发样本 · 优先显示异常项。原始读数始终保留，已处理的记录可按状态回查。</p>
  <div className="learn-row">
   <select aria-label="样本" value={k} onChange={e=>{file(e.target.value);setVersion("");filter("");search("");move(0)}}>{(page?.files||[k]).map(x=><option key={x}>{x}</option>)}</select>
   <select aria-label="算法版本" value={version} onChange={e=>{setVersion(e.target.value);filter("");move(0)}}><option value="">最新版本</option>{page?.versions.map(v=><option key={v.version} value={v.version}>{v.algorithm} · {v.version.split(":").at(-1)}</option>)}</select>
   <select aria-label="类型" value={kind} onChange={e=>{filter(e.target.value);move(0)}}><option value="">全部类型</option>{page?.kinds.map(x=><option key={x}>{x}</option>)}</select>
   <select aria-label="状态" value={state} onChange={e=>{status(e.target.value);move(0)}}><option value="">全部状态</option>{["待复核","已采纳","已退回"].map(x=><option key={x}>{x}</option>)}</select>
   <input placeholder="定位符或原值" value={q} onChange={e=>{search(e.target.value);move(0)}}/>
  </div>
  {error&&<p role="alert">{error} · 请检查本机后端和 S4 导入状态。</p>}
  {page&&<><div className="learn-row"><b>共 {page.total} 条</b>
   <button className="btn sm" disabled={!offset} onClick={()=>move(offset-40)}>上一页</button>
   <select aria-label="记录" value={id} onChange={e=>pick(+e.target.value)}>
    {!page.rows.some(r=>r.id===id)&&<option value={id}>{item?.loc||"选择一条记录"}</option>}
    {page.rows.map(r=><option key={r.id} value={r.id}>{r.issue?"! ":""}{r.loc} · {r.kind} · {r.raw.slice(0,20)}</option>)}
   </select>
   <button className="btn sm" disabled={offset+40>=page.total} onClick={()=>move(offset+40)}>下一页</button></div>
   {!page.files.length&&<p>尚无开发数据。请先按 S4 文档完成本机导入。</p>}</>}
  {item&&<div key={item.id} className="review-grid"><Evidence item={item} pick={pick}/><Form item={item} refresh={()=>{if(page?.rows.length===1&&offset)move(offset-40);refresh(rev+1)}}/></div>}
 </div></div>
}
