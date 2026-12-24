const fs=require('fs'),path=require('path'),z=require('zlib')
const base=path.join(require('os').homedir(),'.dsh','sessions')
const folder=path.resolve(process.argv[2]), stamp=Number(process.argv[3]||0)
const suffix='-'+path.basename(path.dirname(folder))+'-'+path.basename(folder)+'--'
const recover=process.argv[6]==='recover'
const norm=v=>path.resolve(v).toLowerCase()
const magic=Buffer.from('28b52ffd','hex')
const hash=require('crypto')
const budget=Number(process.argv[4]||0), elapsed=Number(process.argv[5]||0)
const round=x=>Math.round(x*1000)/1000
function annotate(d,s,seen){
 let a={}
 try{a=typeof d.arguments==='string'?JSON.parse(d.arguments):d.arguments||{}}catch{}
 const cmd=a.command||'',file=path.basename(a.file_path||a.path||'')
 if(cmd){
   s.command_id=hash.createHash('sha256').update(cmd).digest('hex').slice(0,16)
   s.repeat_of=seen.get(s.command_id)??null
   if(s.repeat_of===null)seen.set(s.command_id,s.step)
 }
 if(/^(answer\.json|evidence\.md|figure\.png|analysis\.(py|R|do)|panel\.csv|keys\.csv|stats\.csv)$/i.test(file))s.target=file
 s.excel_hint=/read_excel|load_workbook|ExcelFile|\.xlsx/i.test(cmd)
 s.action=s.target?'artifact':s.excel_hint?'workbook_reference':/python|\.py\b/i.test(cmd)?'python':cmd?'shell':d.name
}
function finish(m,s){
 const body=JSON.stringify(m.content)||''
 const codes=[...body.matchAll(/\[exit code:\s*(-?\d+)\]/ig)]
 s.exit_code=codes.length?Number(codes.at(-1)[1]):null
 s.failed=!!m.isError||/timed out after|exit code: [1-9]/i.test(body)
 s.result=s.failed?'flagged':'returned'
 if(s.failed)s.reason=body.match(/timed out after|UnicodeEncodeError|FileNotFoundError|ModuleNotFoundError|SyntaxError|ParserError|KeyError|ValueError|PermissionError|TypeError|not recognized/i)?.[0]||(m.isError?'tool_error':'exit_marker')
}
function aggregate(r,steps){
 Object.assign(r,{trace_version:2,open_calls:0,repeat_commands:0,excel_hints:0,flagged_s:0,tool_union_s:0,shell_s:0,late_calls:0})
 let end=0
 for(const s of [...steps].sort((a,b)=>a.start_s-b.start_s)){
   if(s.repeat_of!=null)r.repeat_commands++
   if(s.excel_hint)r.excel_hints++
   if(budget&&s.elapsed_s>=budget*.85)r.late_calls++
   if(s.seconds==null){s.result='unreturned';r.open_calls++;continue}
   if(s.failed)r.flagged_s+=s.seconds
   if(s.tool==='pwsh')r.shell_s+=s.seconds
   const left=Math.max(0,s.elapsed_s),right=Math.min(elapsed||Infinity,s.elapsed_s+s.seconds)
   r.tool_union_s+=Math.max(0,right-Math.max(end,left))
   end=Math.max(end,right)
 }
 for(const k of ['flagged_s','tool_union_s','shell_s'])r[k]=round(r[k])
 if(elapsed)r.unattributed_s=round(elapsed-r.tool_union_s)
}

function parse(file){
 const b=fs.readFileSync(file), events=[]
 for(let i=0;i<b.length;){
   let j=b.indexOf(magic,i+4)
   if(j<0)j=b.length
   events.push(...z.zstdDecompressSync(b.subarray(i,j)).toString().trim().split(/\r?\n/).map(JSON.parse))
   i=j
 }
 const [h]=events
 if(!h.cwd||h.delegationDepth||h.createdAt<stamp*1000-2000)return
 if(recover){
   if(!stamp||!elapsed||h.createdAt>1000*(stamp+Math.min(60,elapsed))||Math.abs(events.at(-1).time/1000-stamp-elapsed)>40)return
 }else if(norm(h.cwd)!==norm(folder))return
 const r={session:h.id,trace:events.some(x=>x.type==='turn/end')?'complete':'partial',calls:0,web:0,requests:0,tool_s:0,max_s:0,failures:0}, seen=new Map(), pending=new Map(), steps=[]
 for(const {type,time,data:d} of events){
   if(type==='turn/end'){
     if(d?.reason?.kind==='error' && d.reason.error?.code==='TRANSPORT')r.failure_type='network'
     else delete r.failure_type
   }
   if(type==='request/header'){
     const c=d.header.config
     r.model=c.model;r.effort=c.reasoningEffort
   }
   if(type==='assistant/message'&&d.usage){
     r.requests++
     for(const k of ['inputTokens','cacheReadTokens','outputTokens','totalTokens','reasoningTokens'])r[k]=(r[k]||0)+(d.usage[k]||0)
   }
   if(type==='tool/call'){
     r.calls++
     if(d.name.startsWith('web_'))r.web++
     const s={step:d.step,tool:d.name,start_s:(time-h.createdAt)/1000}
     s.elapsed_s=round((time-(stamp*1000||h.createdAt))/1000)
     if(budget)s.remaining_s=round(budget-s.elapsed_s)
     annotate(d,s,seen)
     pending.set(d.callId,s);steps.push(s)
   }
   if(type==='tool/result'){
     const m=d.message,s=pending.get(m.source.callId)
     if(!s)continue
     pending.delete(m.source.callId)
     s.seconds=Math.round(time-h.createdAt-s.start_s*1000)/1000
     finish(m,s)
     if(s.failed)r.failures++
     if(s.seconds>r.max_s){r.max_s=s.seconds;r.slowest=s.tool}
     r.tool_s+=s.seconds
   }
 }
 r.tool_s=+r.tool_s.toFixed(2)
 aggregate(r,steps)
 return {metrics:r,steps}
}
const matches=[]
const before=new Set(process.argv[7]&&fs.existsSync(process.argv[7])?JSON.parse(fs.readFileSync(process.argv[7],'utf8')):[])
for(const d of fs.readdirSync(base).filter(d=>recover?/course8_.*-task--$/i.test(d):d.toLowerCase().endsWith(suffix.toLowerCase())||(before.size&&!before.has(d)))){
 const dir=path.join(base,d)
 for(const s of fs.readdirSync(dir)){
   const file=path.join(dir,s,'session.jsonl.zstd')
   if(!fs.existsSync(file))continue
   if(stamp&&fs.statSync(file).mtimeMs<stamp*1000-2000)continue
   const result=parse(file)
   if(result)matches.push(result)
 }
}
if(matches.length!==1)throw Error('Expected one matching session, got '+matches.length)
console.log(JSON.stringify(matches[0]))

