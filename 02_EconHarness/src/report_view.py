"""Local, self-contained presentation. No model-supplied HTML, script or remote assets."""
import json
import re
from html import escape
from publication import LABELS

STYLE="""
*{box-sizing:border-box}body{--ink:#182a40;--muted:#607086;--line:#dde4ed;--blue:#2654b6;--green:#147461;
font:15px/1.72 "Segoe UI","Microsoft YaHei",sans-serif;font-variant-numeric:tabular-nums;color:var(--ink);margin:0;background:#fff;overflow-wrap:anywhere}
main{width:min(100% - 72px,960px);margin:auto;padding:31px 0 60px}
header,footer,.row{display:flex;align-items:center;gap:12px;justify-content:space-between;flex-wrap:wrap}
header{letter-spacing:1.4px;font-size:12px;font-weight:600;color:var(--blue);border-bottom:1px solid var(--line);padding-bottom:14px}
small,footer,.note{font-size:12px;color:var(--muted);letter-spacing:0;font-weight:400}
h1{font:700 clamp(24px,3.5vw,34px)/1.4 "Source Han Serif SC","Songti SC",SimSun,serif;margin:25px 0 15px;letter-spacing:.4px;text-wrap:balance}
h2{font-size:18px;letter-spacing:.3px;margin:30px 0 12px;display:flex;align-items:center;gap:10px}
h2:before{content:'';display:block;height:16px;width:3px;background:var(--blue)}
h3{font-size:15px;margin:16px 0 8px}p{margin:6px 0 12px}
.lead{font-size:17px;line-height:1.85;margin:0 0 17px;max-width:51em}
.metrics{display:grid;grid-template-columns:repeat(auto-fit,minmax(136px,1fr));background:#f3f6fb;border-radius:9px;padding:16px 0;gap:12px 0;margin:20px 0}
.metric{padding:0 20px;border-left:1px solid #dce4f0}.metric:first-child{border:0}
.metric button{font:600 27px/1.35 Georgia,serif;font-variant-numeric:lining-nums tabular-nums;display:block}
button{border:0;background:none;color:var(--blue);font:inherit;cursor:pointer;padding:0;font-variant-numeric:tabular-nums}
button:hover{text-decoration:underline;text-underline-offset:3px}
[popover]{position:fixed;width:min(430px,90vw);border:1px solid var(--line);border-radius:12px;padding:22px;box-shadow:0 20px 75px #10283d36;color:var(--ink);overflow-wrap:anywhere}
[popover]::backdrop{background:#122d4a25}strong.big{font-size:24px}
.tag{font-size:12px;background:#eef3fa;color:#41597e;display:inline-block;border-radius:5px;padding:3px 8px;letter-spacing:0}
.good{color:var(--green);background:#e9f6f2}.warn{color:#8d4a0a;background:#fff4df}.alert{padding:12px 16px;border-left:3px solid #cf902c;margin:14px 0}
.scroller{overflow:auto;margin:8px 0;max-width:100%}table{border-collapse:collapse;width:100%;font-size:14px;white-space:nowrap}
th,td{border-bottom:1px solid var(--line);text-align:right;padding:10px 12px}th{color:#52647c;font-size:12px;background:#f5f7fa;border-top:1px solid #afbece;font-weight:600}
tr>:first-child,.left{text-align:left}tbody tr:hover{background:#f8faff}td button{color:var(--ink)}td button:hover{color:var(--blue)}
tr.focus{background:#f1f6ff;font-weight:600}.wrap td{white-space:normal;vertical-align:top;text-align:left}
details{border-bottom:1px solid var(--line);padding:11px 0}summary{cursor:pointer;font-weight:600;font-size:14px}
summary::marker{color:#7a8fa8}details[open]>summary{margin-bottom:12px}
.flow{display:flex;flex-wrap:wrap;gap:10px}.step{flex:1;min-width:105px;border-top:2px solid #c2d1ed;padding-top:8px}
.step:last-child{border-color:var(--blue)}.step b{font-size:21px;display:block}.step span{font-size:12px;color:var(--muted)}
pre,code{font:12px/1.7 Consolas,monospace;white-space:pre-wrap;overflow-wrap:anywhere}pre{background:#f6f8fb;padding:12px;border-radius:6px;max-height:350px;overflow:auto}
blockquote{margin:12px 0;border-left:2px solid #bacce6;padding-left:14px}ul{padding-left:22px}li{margin:5px 0}
svg{width:100%;display:block}figure{margin:24px 0}figcaption{font-size:13px;font-weight:600}
footer{margin-top:30px;border-top:1px solid var(--line);padding-top:14px}
@media(max-width:620px){main{width:calc(100% - 32px);padding-top:18px}.lead{font-size:15px}th,td{padding:8px}.metric{padding:0 12px}h2{margin-top:22px}}
@media print{main{width:100%;padding:0}body{font-size:11pt}button{color:inherit}details,figure,table,.metrics{break-inside:avoid}h2,h3{break-after:avoid}.scroller{overflow:visible}table{white-space:normal;font-size:9pt}td,th{padding:4px}}
"""

def esc(v):
    return escape(str(v))

def label(v):
    return LABELS.get(v,v)

def fmt(v):
    try:
        x=float(v)
    except (ValueError,TypeError,OverflowError):
        return str(v)
    if isinstance(v,str) and re.match(r'^0\d',v):
        return v
    if abs(x)>=1e10 or 0<abs(x)<.0001:
        return f'{x:.3e}'
    return f'{x:,.4f}'.rstrip('0').rstrip('.') if x%1 else f'{x:,.0f}'

def prose(text):
    # Render research Markdown, but disable embedded HTML, links and images.
    from markdown_it import MarkdownIt
    md=MarkdownIt('commonmark',{'html':False}).enable('table').disable(['image','link','autolink'])
    html=md.render(text)
    html=re.sub(r'<(/?)h[1-6]>',r'<\1h3>',html)
    return html.replace('<table>','<div class="scroller"><table>').replace('</table>','</table></div>')

def fold(title,body,opened=False):
    return '<details'+(' open' if opened else '')+'><summary>'+esc(title)+'</summary>'+body+'</details>'

def dump(data):
    return '<pre>'+esc(json.dumps(data,ensure_ascii=False,indent=2))+'</pre>'

def tag(name,tone=''):
    return f'<span class="tag {tone}">{esc(name)}</span>'

def review_status(e):
    r=e['review']
    if not r:return '无复核记录','warn'
    if not e['review_matches']:return '复核未覆盖本版','warn'
    prefix='模拟复核' if e['simulated'] else '独立复核'
    verdict={'pass':'通过','error':'发现问题','uncertain':'有疑问','unavailable':'未完成'}.get(r.get('verdict'),'待核')
    return prefix+verdict,'good' if verdict=='通过' else 'warn'

def repeated(t,r):
    return (len(t['rows'])==1 and len(t['columns'])==len(r['metrics']) and
            all(c.get('agrees') is True for c in t['rows'][0]) and
            {c['answer'] for c in t['rows'][0]}=={m['source'] for m in r['metrics']})

def chart(data):
    pts=data['points']
    lo=min([0]+[v for _,v in pts])
    hi=max([0]+[v for _,v in pts])
    if hi==lo:return ''
    y=lambda v: 22+(hi-v)/(hi-lo)*136
    w=718/len(pts)
    svg='<svg viewBox="0 0 784 195" role="img" aria-label="逐月回归系数">'
    for v in sorted({hi,0,lo}):
        svg+=f'<path d="M54,{y(v)}h718" stroke="#d6dfeb"/><text x="46" y="{y(v)+4}" text-anchor="end" fill="#61748d" font-size="12">{v:.3f}</text>'
    for i,(t,v) in enumerate(pts):
        color='#3764c3' if v>=0 else '#ac674d'
        svg+=f'<rect x="{54+i*w+w*.13}" y="{min(y(v),y(0))}" width="{w*.74}" height="{abs(y(v)-y(0))}" fill="{color}"><title>{esc(t)} · {esc(v)}</title></rect>'
        if i%max(1,len(pts)//5)==0 and i<len(pts)-1:
            svg+=f'<text x="{54+i*w}" y="184" font-size="12" fill="#61748d">{esc(t)}</text>'
    return '<figure><figcaption>逐月回归系数 β</figcaption>'+svg+'</svg><small>'+esc(data['file'])+' · 按原表顺序，悬停查看各期数值</small></figure>'

def evidence_body(e):
    r=e['review']
    status,tone=review_status(e)
    checks=e['checks']
    count=e['compared']
    html='<div class="row">'+tag('交付指纹一致','good')+tag(status,tone)+tag('已独立复算' if e['replayed'] else '未独立复算')+'</div>'
    html+='<h2>程序核验</h2>'
    html+=f'<p>已核对 {len(e["files"])} 份最终产物的 SHA-256 指纹。'
    if count:
        html+=f'结果表中 {count} 个可定位的数值与 answer.json 比对，发现 {len(e["conflicts"])} 处差异。'
    else:html+='没有可按字段定位并交叉核对的表格数值。'
    html+='</p>'
    if e['conflicts']:html+=fold('数值差异',dump(e['conflicts']),True)
    if e['narrative_numbers']:
        nums=e['narrative_numbers']
        rows=''.join('<tr><td>'+esc(n)+'</td><td>'+esc(' · '.join(paths) or '未定位')+'</td></tr>' for n,paths in nums.items())
        html+=fold('结论与解读中的数字','<small>按数值和展示精度在 answer.json 中查找。匹配项仅供定位，不能确认变量含义。</small><table class="wrap"><tbody>'+rows+'</tbody></table>')
    for item in checks:
        result=item.get('result',{})
        level=result.get('level','未核验')
        html+=fold(f'{level}  ·  '+item.get('check','检查项'),dump(item),level!='PASS')
    if not checks:html+='<p class="note">该候选没有额外的自动检查记录。</p>'
    if e['runtime']:html+=fold('运行时证据 · '+str(e['runtime'].get('status','未记录')),dump(e['runtime']))
    if e['alerts']:html+=fold('研究决策提醒',dump(e['alerts']),True)
    html+='<h2>复核范围</h2><p>'+tag(status,tone)
    if r:
        html+=f'　送审候选 {esc(r.get("candidate","未知"))}　/　最终候选 {esc(e["candidate"])}'
        html+='</p><p>'+esc(r.get('reason') or r.get('error') or '未提供意见')
    html+='</p>'
    if e['sample_flow']:
        html+='<h2>样本变化</h2><div class="flow">'
        for m in e['sample_flow']:
            html+=f'<div class="step"><span>{esc(m["label"])}</span><b>{esc(fmt(m["value"]))}</b></div>'
        html+='</div><small>取自 answer.json 的样本声明，展示数量变化，不代表计算顺序。</small>'
    html+='<h2>数据与字段</h2>'
    for name,sha in e['inputs'].items():
        html+=fold(name,'<small>输入登记 · SHA-256</small><pre>'+esc(sha)+'</pre>')
    if e['fields']:
        rows=''.join('<tr><td>'+esc(x.get('code',''))+'</td><td>'+esc(x.get('label',''))+'</td><td>'+esc(x.get('reason') or x.get('status',''))+'</td></tr>' for x in e['fields'])
        html+=fold('字段登记 · '+str(len(e['fields'])),f'<table class="wrap"><tbody>{rows}</tbody></table>')
    if e['decisions']:html+=fold('研究定义与决策',dump(e['decisions']))
    html+='<h2>研究说明</h2><small>来自 Agent 的 evidence.md，保留原文层级。未验证事项不能视为通过。</small>'
    for section in e['sections']:
        html+=fold(section['title'],prose(section['body']),bool(re.search('风险|局限|未验证',section['title'])))
    html+=fold('最终产物与指纹',dump(e['files']))
    return html

def page(r,e,kind='report',embedded=False):
    evidence=kind=='evidence'
    name='研究证据' if evidence else r['kind']
    dialogs=[]
    def value(item):
        v=item['value']
        try:float(v)
        except (TypeError,ValueError):return esc(label(v))
        key='value'+str(len(dialogs))
        detail='<div class="row"><b>数值来源</b><button popovertarget="'+key+'" popovertargetaction="hide">关闭</button></div>'
        detail+='<strong class="big">'+esc(v)+'</strong><p>'+esc(item['source'])+'</p>'
        if 'agrees' in item:
            detail+=tag('表间一致','good') if item['agrees'] else tag('数值有差异','warn')
            detail+='<p>'+esc(item['answer'])+'<br>'+esc(item['expected'])+'</p>'
        detail+='<small>最终候选 '+esc(e['candidate'])+' · 复现程序 analysis.py</small>'
        dialogs.append(f'<aside popover id="{key}">{detail}</aside>')
        return f'<button popovertarget="{key}" title="{esc(item["source"])}">'+esc(fmt(v))+'</button>'
    def table(t):
        h='<div class="scroller"><table><thead><tr>'
        for k in t['columns']:
            h+='<th>'+esc('系数均值' if t['model'] and k=='mean' else label(k))+'</th>'
        h+='</tr></thead><tbody>'
        for row in t['rows']:
            h+='<tr class="focus">' if t['model'] and row[1]['value'] not in ('alpha','const','intercept') else '<tr>'
            for cell in row:
                h+=('<td class="warn">' if cell.get('agrees') is False else '<td>')+value(cell)+'</td>'
            h+='</tr>'
        return h+'</tbody></table></div><small>'+esc(t['file'])+(' · 表格节选' if t['partial'] else '')+' · 点击数值查看来源</small>'
    html='<header><span>ECONHARNESS　/　'+name+'</span><small>'+esc(r['version'])+'　·　候选 '+esc(r['candidate'])+'</small></header>'
    html+='<h1>'+esc(r['title'])+'</h1>'
    if e['simulated']:html+='<p>'+tag('离线演练 · 模拟模型')+'</p>'
    if r['warnings']:html+='<div class="alert warn">表间数值存在差异，解读前请核查研究证据。</div>'
    unmatched=[n for n,refs in e['narrative_numbers'].items() if not refs]
    if unmatched:html+='<div class="alert warn">解读中的数字尚未在结果字段中定位，请核查　'+esc('、'.join(unmatched))+'</div>'
    if evidence:html+=evidence_body(e)
    else:
        if r['conclusion']:html+='<div class="lead">'+prose(r['conclusion'])+'</div>'
        status,tone=review_status(e)
        html+='<div>'+tag(status,tone)+'　'+tag('已独立复算' if e['replayed'] else '未独立复算')+'</div>'
        if r['metrics']:
            html+='<div class="metrics">'+''.join('<div class="metric"><small>'+esc(x['label'])+'</small>'+value(x)+'</div>' for x in r['metrics'])+'</div>'
        if r['method']:html+='<h2>研究设计</h2>'+prose(r['method'])
        for i,t in enumerate(r['tables']):
            if repeated(t,r):html+=fold('查看汇总表 · '+t['file'],table(t))
            elif i==0:html+='<h2>主要结果</h2>'+table(t)
            else:html+=fold(t['file'],table(t))
            if i==0 and r['chart']:html+=chart(r['chart'])
        if r['findings']:html+='<h2>结果解读</h2>'+prose(r['findings'])
        if r['results'] and (not r['tables'] or len(r['results'])>len(r['metrics'])):
            rows=''.join('<tr><td>'+esc(x['label'])+'</td><td>'+value(x)+'</td></tr>' for x in r['results'])
            html+=fold('结果索引 · answer.json（最多 100 项）','<table><tbody>'+rows+'</tbody></table>')
        if r['limitations']:html+='<h2>研究局限</h2>'+prose(r['limitations'])
        html+=fold('原始研究问题','<p>'+esc(r['task']).replace('\n','<br>')+'</p>')
        if not embedded:html+=fold('研究证据与复核记录',evidence_body(e))
    html+='<footer><span>EconHarness　·　'+name+'</span><span>数值来自最终产物，文字解读来自研究模型</span></footer>'
    return ('<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            '<meta http-equiv="Content-Security-Policy" content="default-src \'none\';style-src \'unsafe-inline\';base-uri \'none\'">'
            '<title>'+esc(name+' · '+r['title'])+'</title><style>'+STYLE+'</style><body><main>'+html+'</main>'+''.join(dialogs)+'</body></html>')

def markdown(r,e):
    lines=['# '+r['title'],r['kind']+' · 候选 '+str(r['candidate'])+' · '+review_status(e)[0],
           '已独立复算' if e['replayed'] else '未独立复算']
    if e['conflicts']:lines.append('**注意，表间数值有差异，请核查 evidence.json。**')
    if any(not x for x in e['narrative_numbers'].values()):lines.append('**文字中有未定位的数字，详见研究证据。**')
    lines.append(r['conclusion'])
    for m in r['metrics']:lines.append(f"- {m['label']}　{m['value']}　({m['source']})")
    if r['method']:lines.extend(['## 研究设计',r['method']])
    for t in r['tables']:
        if repeated(t,r):continue
        rows=[t['columns'],['---']*len(t['columns'])]+[[x['value'] for x in row] for row in t['rows']]
        lines.extend(['## '+t['file']+('（节选）' if t['partial'] else ''),
            '\n'.join('| '+' | '.join(str(x).replace('|','\\|').replace('\n',' ') for x in row)+' |' for row in rows)])
    if r['findings']:lines.extend(['## 结果解读',r['findings']])
    if r['limitations']:lines.extend(['## 研究局限',r['limitations']])
    lines.extend(['## 研究问题',r['task'],'[研究证据](evidence.html) · [结构化报告](report.json)'])
    return '\n\n'.join(lines)+'\n'
