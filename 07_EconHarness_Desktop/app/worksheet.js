// Shared sheet selectors for the data browser and all local tools.
const fullName=v=>v.key+(v.label&&v.label!==v.key?'（'+v.label+'）':'')+(v.unit?' · '+v.unit:'')
let toolName,toolKey,toolNames=[],toolSeq=0,layouts={},previewSeq=0
async function readSheet(name,sheet,start){
 const r=await api('input',{parent:parentTurn,name,sheet,start,apply:start!==undefined})
 return {...r,name,sheet}
}
function rowControls(r,id,action){
 let sheet=r.sheets.length?'<select style="max-width:160px" aria-label="工作表" onchange="'+action+'(+this.value)">'+opts({...r.sheets},String(r.sheet))+'</select>':''
 if(r.typed)return sheet+'<small>内置字段名</small>'
 return '<div class="row wrap">'+sheet+'<span class="tag '+(r.manual?'warn':'good')+'">'+(r.manual?'手动指定':({2:'单行表头',3:'字段名 + 中文名',4:'字段名 + 中文名 + 单位'})[r.auto])+'</span><label>数据起始行　<input type="number" min="2" max="1048576" value="'+r.start+'" id="'+id+'" style="width:92px" onkeydown="if(event.key===\'Enter\')this.parentElement.nextElementSibling.click()" oninput="this.dataset.dirty=1"></label>'+B('应用',action+'('+r.sheet+',startValue("'+id+'"))','outline')+(r.manual?B('自动识别',action+'('+r.sheet+',0)','blue'):'')+'</div>'
}
function startValue(id){
 const n=Number($(id).value)
 if(!Number.isInteger(n)||n<2||n>1048576)throw Error('数据起始行须为不小于 2 的整数')
 return n
}
function sampleGrid(r,limit){
 const cols=r.meta.slice(0,80).map(v=>fullName(v)+(limit>3?' · '+v.kind:''))
 const rows=r.rows.slice(0,limit).map((row,i)=>[i+r.start,...row])
 return '<div class="sheetPreview">'+grid(['行号',...cols],rows)+'</div>'
}
async function preview(i,out=false,sheet=0,start){
 const token=++previewSeq,name=out?Object.keys(d.files)[i]:names[i]
 let prev=dia.open
 if(!prev)modal(name,'<i class="spinner"></i>')
 const r=out?await api('preview',{name,sheet,id:current}):await readSheet(name,sheet,start)
 if(!dia.open||token!==previewSeq)return
 let body
 if(r.meta){
  body=rowControls(r,'previewStart','previewRow')+'<p class="tip">预览前 60 行 · '+r.cols.length+' 列'+(r.cols.length>80?'（显示前 80 列）':'')+'</p>'+sampleGrid(r,60)
 }else body=r.img?'<img style="max-width:100%" src="data:image/png;base64,'+r.img+'">':r.text!==undefined?(name.endsWith('.py')?code(r.text):'<pre>'+E(r.text)+'</pre>'):(r.sheets.length?'<select onchange="preview('+i+','+out+',+this.value)">'+opts({...r.sheets},String(sheet))+'</select>':'')+'<p class="tip">预览前 60 行 · '+r.cols.length+' 列</p>'+grid(r.cols.slice(0,80),r.rows)
 window.previewRow=(s,n)=>preview(i,out,s,n)
 modal(name,body,out?B('打开输出目录','openOut()','outline'):B('加入研究','chosen.add(names['+i+']);kind="research";dia.close();goto("home")','primary'),true)
}
// Keep the actual controls so switching pages preserves selections and results.
let preferredFile='',forms=new Map(), activeTool='profile', formScope='', recentRuns=[], running=new Set()
function resetForms(){
 preferredFile='';forms.clear();recentRuns=[];toolSeq++;formScope=parentTurn
}
function canAnalyze(n){return env.formats.some(ext=>n.toLowerCase().endsWith(ext))}
function toolPage(){return tool(tools[activeTool]?activeTool:Object.keys(env.panels)[0])}
function workStatus(){
 const node=$('localStatus')
 if(node)node.innerHTML=running.size?B('<i class="spinner"></i>'+running.size+' 项本地计算','goto("tools")','blue','查看工具箱'):''
}
function runList(){
 if(!$('runList'))return
 $('runList').innerHTML=recentRuns.length?'<div class="line"></div><small>本次探索</small>'+recentRuns.map((v,i)=>B('<span class="ellipsis">'+E(tools[v.args.tool][1])+' · '+E(v.args.name.split('/').pop())+'</span><small>'+v.status+'</small>','openRun('+i+')','runLink',v.args.name)).join(''):''
}
function openRun(i){
 const run=recentRuns[i]
 if(!run)return
 tool(run.args.tool)
 if(!$('runView'))return
 $('runView').innerHTML='<div class="spread"><b>运行记录</b>'+B('返回参数','toolPage()','blue')+'</div>'
 $('runView').append(run.node)
 $('toolForm').hidden=true
 screenEl.scrollTop=0
}
async function tool(k){
 if(k==='reg'){kind='research';draft+=(draft?'\n':'')+'请先核对数据和可用样本，开展回归分析。\n被解释变量：\n核心解释变量：\n控制变量与固定效应：\n标准误设定：\n输出回归表与样本说明。';goto('home');$('prompt').focus();return}
 if(formScope!==parentTurn)resetForms()
 screenEl.scrollTop=0
 activeTool=k
 if(page!=='tools'){goto('tools');return}
 toolSeq++
 toolName=k;toolKey=tools[k][3]
 toolNames=names.filter(canAnalyze)
 const nav=Object.entries(tools).filter(([id])=>id!=='reg').map(([id,[icon,title,sub]])=>B(I(icon)+title,"tool('"+id+"')","toolTab "+(k===id?'selected':''),sub)).join('')
 layout('工具箱','<div class="bench"><div class="rail">'+nav+'<div class="line"></div>'+B(I('code')+'回归研究草稿',"tool(\'reg\')",'toolTab')+'<div id="runList"></div></div><div class="surface"><div id="runView"></div><div id="toolForm"></div></div></div>','<small>本地计算 · 不调用模型</small>')
 runList()
 const host=$('toolForm')
 if(!toolNames.length){
  host.innerHTML='<h3>'+tools[k][1]+'</h3><p class="tip">选择包含 CSV、TSV、XLSX 或 Parquet 数据的工作文件夹。</p>'+B(I('folder')+'选择工作文件夹','folder()','outline')
  return
 }
 if(forms.has(k)){
  const saved=forms.get(k)
  layouts=saved.layouts
  host.append(saved.node)
  if(saved.latest)$('output').replaceChildren(saved.latest.node)
  if(!saved.ready)await changeSheet('source',saved.layouts.source?.sheet||0)
  return
 }
 layouts={}
 const node=document.createElement('div')
 node.className='column'
 forms.set(k,{node,layouts})
 host.append(node)
 let a=preferredFile?toolNames.indexOf(preferredFile):toolNames.findIndex(t=>chosen.has(t)),b=toolNames.findIndex((t,i)=>i!==a&&chosen.has(t))
 if(a<0)a=0
 if(b<0||b===a)b=a===0?1:0
 const select=(label,id,i)=>'<div class="spread"><b>'+label+'</b><select class="fill" id="'+id+'" onchange="changeSheet(\''+id+'\',0)">'+opts({...toolNames},String(i))+'</select></div><div id="'+id+'Layout"></div>'
 node.innerHTML='<div class="spread"><h3>'+tools[k][1]+'</h3>'+B('刷新预览','changeSheet("source",layouts.source?.sheet||0)','blue')+'</div><small>'+tools[k][2]+'</small>'+select('数据文件','source',a)+(env.controls[toolName].secondary?select('对照文件','second',b):'')+'<div id="vars"></div><div class="spread"><small id="toolError" class="red" role="alert"></small><button id="runTool" class="primary" onclick="calculate()">'+I('play')+'运行工具</button></div><div id="output"></div>'
 await changeSheet('source',0)
}
function primaryRow(sheet,n){return changeSheet('source',sheet,n)}
function secondRow(sheet,n){return changeSheet('second',sheet,n)}
async function changeSheet(id,sheet,start){
 const token=++toolSeq
 const button=$('runTool'), form=forms.get(toolName)
 form.ready=false;form.latest=null
 button.disabled=true
 $('output').innerHTML='';$('toolError').textContent='';$('vars').innerHTML=''
 delete layouts[id]
 const ids=env.controls[toolName].secondary?['source','second']:['source']
 for(let side of ids){
  let name=toolNames[$(side).value]
  if(!name){$('toolError').textContent='请选择对照表';return}
  if(layouts[side]?.name===name)continue
  let dest=$(side+'Layout')
  dest.innerHTML='<i class="spinner"></i>'
  let r
  try{r=await readSheet(name,side===id?sheet:0,side===id?start:undefined)}
  catch(e){if(token!==toolSeq)return;$('toolError').textContent=e.message;dest.innerHTML=B('恢复自动识别',"changeSheet('"+side+"',0,0)",'outline');throw e}
  if(token!==toolSeq||!$('vars'))return
  layouts[side]=r
  if(side==='source')preferredFile=name
  for(const [k,other] of forms){
   if(k!==toolName&&Object.values(other.layouts).some(x=>x.name===name&&x.sheet===r.sheet&&(x.start!==r.start||x.version!==r.version)))forms.delete(k)
  }
  dest.innerHTML=rowControls(r,side+'Start',side==='source'?'primaryRow':'secondRow')+'<details '+(ids.length===1?'open':'')+'><summary>数据预览 · 第 '+r.start+' 行起</summary>'+sampleGrid(r,3)+'</details>'
 }
 const {keys,numeric:descriptive,columns}=env.controls[toolName]
 const meta=layouts.source.meta
 form.ready=true;button.disabled=!!form.pending
 if(!columns)return
 $('vars').innerHTML='<div class="spread"><b>'+(keys?'选择主键':'选择变量')+'</b>'+B(descriptive?'全选数值 / 取消':'全选 / 取消','toggleVariables()','blue')+'</div><div class="row wrap scroll" style="max-height:195px">'+meta.map((v,i)=>{
   let skip=descriptive&&['文本','日期','代码','分类'].includes(v.kind)||layouts.second&&!layouts.second.cols.includes(v.key)
   let checked=descriptive&&v.kind==='数值'?'checked':''
   return '<label class="variable '+(skip?'skip':'')+'"><input type="checkbox" value="'+i+'" '+checked+' '+(skip?'disabled':'')+' data-numeric="'+(v.kind==='数值')+'">'+E(fullName(v))+'<small>'+v.kind+'</small></label>'
 }).join('')+'</div>'
}
function toggleVariables(){
 const a=[...$('vars').querySelectorAll('input:not(:disabled)')].filter(x=>!env.controls[toolName].numeric||x.dataset.numeric==='true')
 const on=!a.every(x=>x.checked)
 a.forEach(x=>x.checked=on)
}
function resultView(toolKey,r,cols,t,rates={}){
 const label=k=>fullName(r.meta[r.cols.indexOf(k)])
 let h=''
 if(toolKey==='profile')h='<h3>'+N(t.rows)+' 行　'+N(t.column_count)+' 列</h3>'+grid(['字段','中文名','推断类型','单位'],r.meta.map(v=>[v.key,v.label,v.kind,v.unit]))
 else if(toolKey==='diagnose_values')h='<small>原始分布 · 不改变观测 · 非空无效值不计入分位数</small>'+grid(['变量','有效','缺失','无效','最小值','P1','P25','中位数','P75','P99','最大值'],Object.entries(t.diagnosis).map(([k,v])=>[k,v.valid,v.missing,v.invalid,...v.quantiles].map((x,i)=>i?N(x):x)))
 else if(toolKey==='fields'||toolKey==='describe'){
  const valid=cols.filter(k=>!t[k].error),bad=cols.filter(k=>t[k].error)
  if(valid.length&&toolKey==='fields')h=grid(['变量','有效','缺失','缺失率','唯一值','可转数值'],valid.map(k=>{let x=t[k];return [label(k),N(x.nonempty),N(x.missing),rates[k]==null?'—':(100*rates[k]).toFixed(3)+'%',N(x.unique),N(x.numeric_parseable)]}))
  if(valid.length&&toolKey==='describe')h='<small>全表原值 · 排除空单元格 · 样本标准差</small>'+grid(['变量','有效','缺失','均值','标准差','最小值','P25','中位数','P75','最大值'],valid.map(k=>{let x=t[k];return [label(k),N(x.n),N(x.missing),...[x.mean,x.sd,x.min,x.p25,x.median,x.p75,x.max].map(n=>n==null?'—':+n.toPrecision(8))]}))
  if(bad.length)h+='<div class="tip">以下变量未参与统计</div>'+grid(['变量','原因'],bad.map(k=>[label(k),t[k].error]))
 }else if(toolKey==='check_keys')h=grid(['判定','总行数','缺失主键','多余重复行'],[[t.level,N(t.rows),N(t.missing_keys),N(t.duplicate_excess)]])
 else h=grid(['观察判定','原行数','对照行数','新增成员','移出成员'],[[t.level,N(t.before.rows),N(t.after.rows),N(t.added),N(t.removed)]])
 return h+box('原始结果',t)
}
async function exportRun(id){
 const run=recentRuns.find(v=>v.args.run===id)
 if(run&&await api('tool_export',{data:{parameters:run.args,result:run.result}}))toast('已保存完整结果')
}
function toResearch(id){
 const run=recentRuns.find(v=>v.args.run===id)
 if(!run)return
 const a=run.args
 if(a.folder!==env.folder||a.parent!==parentTurn)return toast('请回到原研究和工作目录')
 chosen.add(a.name)
 if(a.other)chosen.add(a.other)
 draft+=(draft?'\n':'')+'请核对本次'+tools[a.tool][1]+'的结果并继续分析。数据来源为 '+a.name+'（工作表 '+(a.sheet+1)+'，第 '+a.start+' 行起）'+(a.other?'，对照 '+a.other+'（工作表 '+(a.otherSheet+1)+'，第 '+a.otherStart+' 行起）':'')+'。\n'+JSON.stringify(run.result).slice(0,1500)+(JSON.stringify(run.result).length>1500?'…（节选）':'')
 kind='research';goto('home')
}
async function calculate(){
 const form=forms.get(toolName)
 if(!form?.ready||form.pending)return
 const dirty=form.node.querySelector('input[data-dirty]')
 if(dirty){dirty.focus();return fail(Error('请先应用起始行设置'))}
 const r=layouts.source,b=layouts.second,key=toolKey
 const cols=[...$('vars').querySelectorAll('input:checked')].map(x=>r.cols[x.value])
 if(!cols.length&&env.controls[toolName].columns)return fail(Error('请选择变量'))
 const args={parent:parentTurn,name:r.name,sheet:r.sheet,start:r.start,version:r.version,other:b?.name,otherSheet:b?.sheet,otherStart:b?.start,otherVersion:b?.version,cols,tool:toolName}
 args.run=Array.from(crypto.getRandomValues(new Uint32Array(4))).join('-');args.folder=env.folder
 const node=document.createElement('section'), button=$('runTool')
 const run={node,args,status:'运行中'}
 form.latest=run;form.pending=true;button.disabled=true
 recentRuns.unshift(run);running.add(run);workStatus();runList()
 for(const part of form.node.querySelectorAll('details'))part.open=false
 $('output').replaceChildren(node)
 const begin=performance.now()
 const elapsed=()=>performance.now()-begin<100?'不足 0.1 秒':((performance.now()-begin)/1000).toFixed(1)+' 秒'
 const info='<small title="'+E(args.name)+'">'+E(args.name.split('/').pop())+' · 工作表 '+(r.sheet+1)+' · 第 '+r.start+' 行起'+(b?' · 对照 '+E(b.name)+' / 工作表 '+(b.sheet+1)+' / 第 '+b.start+' 行起':'')+'</small>'
 const show=events=>node.innerHTML='<div class="line"></div>'+info+events.slice(-4,-1).map(v=>'<div class="tip">'+E(v)+'</div>').join('')+'<div class="row progress" role="status"><i class="spinner"></i>'+E(events.at(-1)||'正在提交')+' · '+elapsed()+'</div>'
 show([])
 node.scrollIntoView({block:'nearest'})
 let busy=false
 const poll=setInterval(async()=>{
  if(busy)return
  busy=true
  try{const events=await api('tool_progress',{run:args.run});if(running.has(run)&&events.length)show(events)}
  catch{}finally{busy=false}
 },550)
 try{
  const {result,events,missing_rates}=await api('tool',args)
  run.result=result;run.status='完成'
  node.innerHTML='<div class="line"></div><div class="spread"><h3>计算结果</h3><span class="tag good">已完成 · '+elapsed()+'</span></div>'+info+
   '<details><summary>执行过程</summary>'+events.map(x=>'<div class="tip">'+E(x)+'</div>').join('')+'</details>'+resultView(key,r,cols,result,missing_rates)+
   '<div class="row">'+B('导出 JSON','exportRun("'+args.run+'")','outline')+B('带入研究草稿','toResearch("'+args.run+'")','blue')+'</div>'
  if(node.isConnected)node.scrollIntoView({block:'nearest'})
  else toast(tools[args.tool][1]+'已完成，可在工具箱查看')
 }catch(e){
  run.status='失败';node.innerHTML=info+'<p class="red" role="alert">'+E(e.message)+'</p>'
  if(!node.isConnected)toast('本地计算失败，请回工具箱查看')
 }finally{
  clearInterval(poll);running.delete(run);form.pending=false;button.disabled=!form.ready;runList();workStatus()
 }
}
