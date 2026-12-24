from metrics import *
from presentation import full
from collections import Counter
seed=p/'build_inputs'
initial=get(seed/'base_fields.json')
tasks=initial['tasks'];gold=initial['gold'];review=initial['review']
packs=json.loads(json.dumps(initial['packs']).replace('STK_LISTEDCOINFOANL','上市公司基本信息'))
packs['D']=['TRD_Mnth']
modules='数据发现与任务可行性 研究主体与观测单位 时间匹配与未来信息 变量定义与符号 数据质量与插补 多表匹配与频率转换 市场变量与收益率 构造边界与异常值 描述统计与面板权重 可视化与解释 样本冻结与复现'.split()
groups=[[1,2,3,4,5,6,51,52],[7,8,10,19,20,53,54],[11,30,33,*range(55,65)],[*range(12,19),65],[21,22,23,*range(66,76)],[*range(26,30),31,32,76,77,78],[37,*range(79,86)],[9,24,25,34,35,36,*range(86,92)],[*range(38,45),92,93],[*range(45,51),94],list(range(95,101))]
diag={9,11,17,19,20,22,27,28,33,36,51,54,56,58,61,67,71,75,77,81,84,86,89,96,99}
judge={1,2,3,5,6,7,8,12,13,14,15,16,18,21,23,24,29,40,42,45,46,47,48,49,50,52,53,65,66,74,82,87,94,97,100}
def key(i):return f'Q{i:02}'
gold['Q01']['basic']='上市公司基本信息.xlsx'
gold['Q02']['age_field']='公司成立日期'
gold['Q08']['basic']=['股票代码','统计截止日期']
gold['Q13']=dict(established='公司成立日期',listed='首次上市日期')
gold['Q22']=dict(rows=len(s),blank=int(s['公司成立日期'].isna().sum()),unmatched=len(df)-len(joint))
gold['Q26']=dict(matched=len(joint),left_only=len(df)-len(joint),right_only=len(s)-len(joint))
absent=sorted(set(a.index.get_level_values(0))-set(s.index.get_level_values(0)))
gold['Q27']=dict(absent=absent,rows=int(a.index.get_level_values(0).isin(absent).sum()))
complete=sum(joint.groupby(level=0).size()==11)
gold['Q29']=dict(firms=complete,rows=complete*11)
gold['Q45']['rates']=(joint.groupby(level=1).size()/a.groupby(level=1).size()).tolist()
for t in tasks.values():
 t['rules']=[x for x in t['rules'] if '十位' not in x]
 if t['pack'] in ('F','X'):
  t['deliver']=t['deliver'].replace('原始代码','原始列名').replace('字段代码','字段原名')
tasks['Q05']['question']='要研究盈利与专利申请的关系。能否据本包统计企业年度专利申请量？同时指出可用的盈利字段和无法继续的环节。'
tasks['Q27']['deliver']+=' 没有缺席证券时返回空数组。'
tasks['Q29']['deliver']+=' 说明固定样本是否适合描述每年全部企业。'
tasks['Q45']['deliver']+=' 评价是否应因未匹配而删除整年。'
def add(q,deliver,ans,goal,checks,pack='F',scope=None):
 k=key(len(tasks)+1)
 t=dict(id=k,pack=pack,question=q,deliver=deliver,scope=scope or ('2015—2025 年，按证券与自然月识别记录。' if pack=='D' else tasks['Q26']['scope']),rules=[],chart=k=='Q94',code=True,instruction=tasks['Q01']['instruction'],outputs=tasks['Q38']['outputs'].copy())
 props={}
 for j,x in ans.items():
  y=x[0] if isinstance(x,list) else x
  prop=dict(type='boolean' if isinstance(y,bool) else 'string' if isinstance(y,str) else 'integer' if isinstance(y,(int,np.integer)) else 'number')
  props[j]=dict(type='array',items=prop) if isinstance(x,list) else prop
 t['schema']=dict(type='object',properties=props,required=list(props),additionalProperties=False)
 t['fields']='、'.join(j+' ('+('array['+x['items']['type']+']' if 'items' in x else x['type'])+')' for j,x in props.items())
 tasks[k]=t;gold[k]=ans
 review.append(dict(id=k,origin='新增',free=[],goal=goal,checks=checks.split('|')))
add('同事把差错更正日期当作首次披露日。请审查并盘点影响范围。','field 填资产表更正日期列名，marked 为发生差错更正的记录数，usable 表示该列能否直接当首次披露日。',dict(field='DeclareDate',marked=sum(pd.to_numeric(__import__('source').table('FS_Combas').loc[a.index,'IfCorrect'])==1),usable=False),'辨别日期语义','核对字段说明及标记|指出不能据此恢复首次公开信息')
add('仅有月交易资料，能否逐笔还原分红送转？请确定可做的收益比较。','events 表示能否还原事件明细，pairs 为两类月回报均非空的记录数。说明可选口径。',dict(events=False,pairs=m[['Mretwd','Mretnd']].dropna().shape[0]),'判断事件资料充分性','区分事件与收益|给出可执行比较及局限','D')
add('准备构建公司年度表，应如何检查基本信息的唯一性？','id 填公司标识列，firms 为公司数，duplicate 为出现多行的公司年度键数。论证选键依据。',dict(id='上市公司ID',firms=s['上市公司ID'].nunique(),duplicate=sum(s.groupby(['上市公司ID','year']).size()>1)),'明确公司年度','公司标识不同于证券标识|验证唯一性与空键','F','2015—2025 年基本信息年末快照。')
add('同事把每个证券年度只保留一行作为月度面板。检查损失。','rows 为原行数，lost 为损失行数，duplicates 为重复证券月份键数。',dict(rows=len(m),lost=len(m)-m.groupby(level=[0,1]).ngroups,duplicates=int(m.index.duplicated().sum())),'识别月度粒度','年度不能替代月份|展示重复检查','D')
mi=m.reset_index();mi['serial']=mi.year*12+mi.month-1
def report(lag):
 idx=pd.MultiIndex.from_arrays([mi.Stkcd,mi.year-lag])
 return allb.assets.reindex(idx).to_numpy()
h1=mi.month<=6
safe=report(1+h1.astype(int))
def pair(x):return dict(count=int(np.isfinite(x).sum()),mean=float(np.nanmean(x)))
def yr(x):return x.groupby(level=1).mean().tolist()
tim='2015—2025 年逐个已观测证券月，年报用同证券12月31日合并总资产（元），允许2014年基期。固定假设不代表真实公告日。'
add('以六月末为换档点，给月度面板附上年报资产。','1—6月用 t−2 年，7—12月用 t−1 年，t 为月份所属自然年。count 为有效月数，mean 为匹配资产的等权均值。',pair(safe),'执行六月末规则','检查六月与七月|无历史则留空','M',tim)
add('原程序全年都使用上年年报。若年报假定五月初才可用，有多少观测可能提前取数？','early 统计1—4月成功取得上年资产的月数。修正为1—4月用前两年、其余用上年，报有效月数 count 与均值 mean。',dict(early=sum((mi.month<=4)&np.isfinite(report(1))),**pair(report(1+(mi.month<=4).astype(int)))),'排查前视','定位提前月份|说明固定假设局限','M',tim)
ret=pd.Series(mi.Mretwd.to_numpy(),index=pd.MultiIndex.from_arrays([mi.Stkcd,mi.serial]))
def shift(k):return ret.reindex(pd.MultiIndex.from_arrays([mi.Stkcd,mi.serial+k])).to_numpy()
def window(lo,hi):return np.prod([1+shift(i) for i in range(lo,hi+1)],axis=0)-1
prices='2015—2025 年，以已有记录的证券月 t 为锚点，使用含现金红利再投资的月收益率（小数）。逐个锚点独立判断。对该证券，仅要求当前锚点对应的收益窗口内各自然月都在样本期内、有记录且收益非缺失。窗口不完整时只剔除该锚点，不要求证券全期连续。若 t 不在收益窗口内，t 月收益缺失仍保留锚点。count 为有效锚点数，mean 为各有效锚点等权均值。'
for q,x,goal,check in [
 ('取上一个自然月收益作为短期反转信号。',shift(-1),'月度滞后','跨年正确|排除断月'),
 ('同事将最近一月也纳入动量。请修正，复合 t−12 到 t−2 月的收益。',window(-12,-2),'跳月动量','窗口恰为11个月|跳过最近月'),
 ('生成下一自然月收益标签，解释为何不能作为当期预测特征。',shift(1),'区分标签和特征','末端截断|标签不回流'),
 ('计算未来三个月 t+1 至 t+3 的累计复合收益。',window(1,3),'多期标签','三期完整|不含当月'),
 ('同事把收益窗口写成自然年。应改为当年5月至次年4月。',window(0,11)[mi.month==5],'跨年窗口','仅五月起算|末端窗口不足排除')]:
 add(q,'提交 count 和 mean，列举一个窗口的起止月份。',pair(x),goal,check,'D',prices)
for lag in (2,3):
 x=allb.assets.reindex(pd.MultiIndex.from_arrays([a.index.get_level_values(0),a.index.get_level_values(1)-lag])).to_numpy()
 add('为资产面板构造滞后'+str(lag)+'个自然年的总资产。','仅要求两端有值。count 为成功数，mean 为滞后金额平均值（元）。'+('审查直接按行移动的风险。' if lag==2 else '说明为何这一步无法证明因果关系。'),pair(x),'自然年滞后','核对历年键|不强制中间连续','F',tasks['Q33']['scope'])
add('当季最后一个月末才可见该季收益。生成季度末向后一个自然月的收益标签。','锚点限定3、6、9、12月，提交 count 和 mean。',pair(shift(1)[mi.month%3==0]),'季度对月度','次月非次季|跨年不丢失','D',prices)
add('给资产规模和证券月回报建立同一份变量字典。','assets、ret 填期末总资产和含红利再投资月回报字段。证据列出符号、单位、来源、时间下标及频率。',dict(assets='A001000000',ret='Mretwd'),'混频符号','区分月和年下标|说明单位和可得性','M')
vs='2015—2025 年，年末合并资产表中的交易性金融资产（元）。原始零值有效，处理仅针对空白，不增加证券年度。'
add('缺失集中在哪些年份？能否认定随机缺失？','rates 按年升序报告缺失比例，说明能和不能作出的推断。',dict(rates=yr(v.isna())),'缺失分布','使用各年分母|不凭频率认定机制','F',vs)
add('有人把所有空白改成零。核查均值变化，并判断依据是否充分。','before 为原有效值均值，after 为填零后均值。',dict(before=v.mean(),after=v.fillna(0).mean()),'填零敏感性','保留原零|不把情景当事实','F',vs)
def impute(q,x,method,check):
 add(q,'filled 为新增非空数，remaining 为剩余空白数，mean 为处理后的有效均值。说明适用限制。',dict(filled=x.count()-v.count(),remaining=x.isna().sum(),mean=x.mean()),method,check+'|说明样本或时间限制','F',vs)
impute('用全体已观测值的均值插补，讨论离散程度可能如何变化。',v.fillna(v.mean()),'均值插补','均值不变并非分布不变')
impute('用全体已观测值的中位数插补，说明极值的影响。',v.fillna(v.median()),'中位数插补','用原始非缺失样本')
impute('按年份分别用本年已观测中位数插补，无有效值则保留空白。',v.fillna(v.groupby(level=1).transform('median')),'组内插补','不跨年')
impute('同事把整张表直接前向填充。改为同证券最近一次历史观测填充，不限间隔。',v.groupby(level=0).ffill(),'前向填充','不跨证券且保留前端空白')
impute('在回顾性情景下按证券用最近的未来有效值后向填充。解释预测用途风险。',v.groupby(level=0).bfill(),'后向填充','不外推末尾')
wide=v.unstack().T
interp=wide.interpolate(method='index',limit_area='inside').T.stack().reindex(v.index)
impute('在同证券前后有效观测之间按自然年距离线性插值，两端不外推。',interp,'线性插值','不为不存在的年份造行')
low=a<=a.groupby(level=1).transform('median')
add('交易性金融资产缺失是否与资产规模有关？','按各年总资产中位数分组，等于归入低组。small、large 分别为两组跨年汇总缺失率。解释可能原因并建议处理方法。',dict(small=v[low].isna().mean(),large=v[~low].isna().mean()),'缺失与规模','按年划组后合并计数|区分关联与因果')
add('研究助理声称删除交易性金融资产空白不会改变总资产统计。检验该说法。','all_mean、complete_mean 分别为全部和仅交易性金融资产非空时的总资产均值（元），removed 为删除数。',dict(all_mean=a.mean(),complete_mean=a[v.notna()].mean(),removed=v.isna().sum()),'样本选择','重算共同样本|不凭均值判断无偏')
quarterkeys=[mi.Stkcd.to_numpy(),mi.year.to_numpy(),((mi.month-1)//3).to_numpy()]
qtr=m.Mretwd.groupby(quarterkeys)
qr=(1+m.Mretwd).groupby(quarterkeys).prod()-1
add('把月收益转为自然季度收益。','含红利再投资，三个月均有效才复合。count 为有效证券季数，mean 为等权季度收益均值。',pair(qr[qtr.count()==3]),'月转季','按自然季|复合而非相加','D')
dec=m.xs(12,level=2)
matched=df.join(dec,how='inner')
add('助理把各月市值求和作为年末规模，请纠正。','仅匹配同年12月总市值。count 为与年末资产表成功匹配的有效数，mean 为平均市值（元）。',pair(matched.Msmvttl*1000),'存量对齐','仅用十二月|千元转元','M')
add('将年末负债率附在同年各月，仅作事后分组。','负债率为负债合计除以期末资产。count 为成功匹配月数，mean 为逐月记录等权负债率均值。说明为何不能直接预测这些月份。',pair(report(0)*0+lev.reindex(pd.MultiIndex.from_arrays([mi.Stkcd,mi.year])).to_numpy()),'年度展开','按月加权|事后信息不能前置','M')
add('核查12月流通市值与总市值。','total、floating 分别为两者中总市值和流通市值的均值（元），above 为流通大于总市值的记录数。',dict(total=dec.Msmvttl.mean()*1000,floating=dec.Msmvosd.mean()*1000,above=sum(dec.Msmvosd>dec.Msmvttl)),'市值定义','识别总股本与流通股本|核对计价单位','D')
from decimal import Decimal
import csv
with (d/'TRD_Mnth.csv').open(encoding='utf-8-sig') as fp:
 differences=[abs(Decimal(row['Mretwd'])-Decimal(row['Mretnd'])) for row in csv.DictReader(fp) if row['Mretwd'] and row['Mretnd']]
add('比较含与不含现金红利再投资的月收益。','按配对有效月，以源表十进制数比较，恰等于阈值不计。different 为绝对差超过0.000001的记录数，spread 为前者减后者的均值。',dict(different=sum(x>Decimal('0.000001') for x in differences),spread=(m.Mretwd-m.Mretnd).mean()),'收益口径','配对比较|差额不等于分红金额','D')
add('同事把每一条最新股本变动日期非空的月记录都算成一次增发，是否成立？','dated 为非空行数，distinct 为非空证券与变动日期组合数，identified 表示能否据此确认增发类型。',dict(dated=m.Capchgdt.count(),distinct=mi.dropna(subset=['Capchgdt']).drop_duplicates(['Stkcd','Capchgdt']).shape[0],identified=False),'公司行动去重','同日期可能反复出现|日期不证明类型','D')
add('低交易天数足以证明停牌吗？','short 为交易天数小于10且非空的月数，zero 为交易股数明确为零的月数。说明额外证据。',dict(short=sum(m.Ndaytrd<10),zero=sum(m.Mnshrtrd==0)),'交易状态','区分少交易与无记录|保留不确定性','D')
add('以月末总市值与月收盘价反推发行股数。','价格严格为正且市值有效才计算。count、mean 分别为有效记录数和反推股数均值（股）。说明舍入局限。',pair((m.Msmvttl*1000/m.Mclsprc).where(m.Mclsprc>0)),'量纲反推','股价与市值同月|估计值并非精确股本','D')
add('有人用收益空白代表零收益，检查两者有无区别。','按含红利再投资月收益，missing 为缺失数，zero 为明确零数，gap 为填零均值减原有效均值。',dict(missing=m.Mretwd.isna().sum(),zero=sum(m.Mretwd==0),gap=m.Mretwd.fillna(0).mean()-m.Mretwd.mean()),'缺失收益','保留真实零|说明覆盖影响','D')
add('按流通股占比描述年末市场结构。','12月流通市值除以总市值，总市值须为正。count 为有效数，mean 为逐证券月等权均值。',pair((dec.Msmvosd/dec.Msmvttl).where(dec.Msmvttl>0)),'流通占比','分母筛选|不能使用合计之比','D')
e=df.equity
add('助理把非正权益企业和亏损企业一起删除。审查期末权益回报率。','negative、zero 统计负权益和零权益；mean 为仅权益为正时净利润除以期末权益的均值，保留亏损。',dict(negative=sum(e<0),zero=sum(e==0),mean=(n/e)[e>0].mean()),'分母边界','区分负权益与亏损|说明零分母处理')
add('研究亏损企业的资产回报率，能否直接删除所有负值？','count 为净利润负且资产为正的记录数，mean 为该组净利润除以期末资产的均值。给出建议。',pair(roa[(n<0)&(a>0)]),'保留经济负值','分子符号正确|讨论删除偏差')
add('用总资产构造企业规模，并检查单位影响。','yuan 和 wan 为正资产以元及万元计时自然对数均值，excluded 为非正或空值数。',dict(yuan=np.log(a[a>0]).mean(),wan=np.log(a[a>0]/10000).mean(),excluded=sum(~(a>0))),'对数变换','先检查定义域|解释加性平移')
def clip(x):return x.clip(*x.quantile([.01,.99]))
add('同事认为先处理分子分母再求负债率与直接处理比率完全相同。验证。','全样本双侧P1/P99缩尾。first 为负债合计与总资产分别缩尾后相除的均值，last 为逐行相除后缩尾的均值。',dict(first=(clip(l)/clip(a)).mean(),last=clip(lev).mean()),'处理顺序','独立求阈值|解释差异')
cl=l.groupby(level=1).transform(clip)
add('比较按年与混合缩尾对总负债的影响。','双侧P1/P99。annual、pooled 分别报逐年处理和全期处理后的总体均值（元），changed 为按年处理改变的记录数。',dict(annual=cl.mean(),pooled=clip(l).mean(),changed=sum(cl!=l)),'分年缩尾','分年定界再汇总|不对年度均值简单平均')
tr=n[n.between(*n.quantile([.01,.99]))]
add('比较净利润的截尾和缩尾。','全样本P1/P99，边界相等保留。kept 为截尾后条数，trim、winsor 为截尾与缩尾后的均值（元）。',dict(kept=len(tr),trim=tr.mean(),winsor=clip(n).mean()),'截尾与缩尾','区分替换与删除|说明样本变化')
for field,title in [('Msmvttl','总'),('Msmvosd','流通')]:
 w=matched[field];r=matched.debt/matched.assets
 add('按年末'+title+'市值加权计算全期资产负债率。','同证券同年12月正市值匹配，负债合计除以期末总资产。count 为有效数，weighted 为跨年一次归一化加权均值，equal 为同样本等权均值。',dict(count=len(r),weighted=np.average(r,weights=w),equal=r.mean()),title+'市值权重','权重口径与频率|共同样本对比','M')
add('可视化交易性金融资产的年度缺失情况，判断可比性。','missing、base 按年升序列空白数和年末合并记录数。提交 output/figure.png，展示缺失率并标明分母。',dict(missing=v.isna().groupby(level=1).sum().tolist(),base=v.groupby(level=1).size().tolist()),'缺失率图','图表和分母一致|不武断归因')
tasks['Q94']['outputs']['figure']='output/figure.png'
add('冻结一版可复算的公司年度样本，给数据版本建立指纹。','hash 填资产表原文件 SHA-256 小写摘要，rows 填与基本信息内连接后的行数。证据中记录各输入文件摘要、版本、筛选日志及依赖版本。',dict(hash=sha(d/'FS_Combas.xlsx'),rows=len(joint)),'冻结输入','检查工作簿原始字节|独立复核各步计数')
add('同事认为只要记录了资产表行数就能还原公司年度样本。请审计。','before、after 分别报资产表与年末基本信息内连接前后行数，lost 按年份升序列损失数。列出被排除的键及原因。',dict(before=len(a),after=len(joint),lost=(a.groupby(level=1).size()-joint.groupby(level=1).size()).tolist()),'筛选轨迹','逐年守恒|列明剔除原因与键')
add('为后续研究选择固定面板或非平衡面板，并给出可复算理由。','先按公司ID统计基本信息年末快照。all_rows 为全部公司年度数，balanced 为11年均在的公司年度数。说明两者适用目标并声明采用哪一种。',dict(all_rows=len(s),balanced=sum(s.groupby('上市公司ID').size()==11)*11),'冻结样本选择','覆盖与可比性权衡|给出明确版本和筛选条件')
add('验证记录顺序改变后资产统计能否复现。','按原顺序和种子42随机打乱后各算一次资产总计均值（元）。mean 报原均值，stable 表示四舍五入到分后一致。记录软件版本和种子。',dict(mean=a.mean(),stable=bool(round(a.mean(),2)==round(a.sample(frac=1,random_state=42).mean(),2))),'变形测试','实际执行扰动|报告两次结果与依赖')
add('复核同事把重复年度当作额外观测的做法。改用公司年度唯一键，输出冻结清单。','年末基本信息匹配资产表。rows 为内连接行数，keys 为不同公司ID与年份组合数。提交 output/keys.csv 两列 firm_id,year，按公司ID字符串和年份升序。',dict(rows=len(joint),keys=joint.groupby(['上市公司ID','year']).ngroups),'键级复现','键集比对|保留前导零')
panel=joint.reset_index().rename(columns={'上市公司ID':'firm_id','Stkcd':'security'})
panel['lev']=panel.debt/panel.assets;panel['roa']=panel.profit/panel.assets
panel=panel[['firm_id','year','security','assets','debt','profit','lev','roa']].sort_values(['firm_id','year'])
assert not panel.duplicated(['firm_id','year']).any()
panel.to_csv(p/'panel.csv',index=False)
panel[['firm_id','year']].to_csv(p/'keys.csv',index=False)
cols=list(panel)[3:]
stats=panel[cols].describe().T
stats.columns=['count','mean','sd','min','p25','median','p75','max']
stats.to_csv(p/'stats.csv',index_label='variable')
add('为比较样本公司规模、负债水平和盈利能力，交付一份公司年度分析数据集及完整描述统计。说明适用范围和潜在样本偏差。','按证券和年末日内连接基本信息、资产表和利润表，以公司ID和年份唯一，不缩尾。金额单位为元，panel.csv 中资产总计、负债合计、净利润均保留两位小数，分母须正。rows、firms 报行数和公司数，lev_mean、roa_mean 报等权均值。提交 UTF-8 output/panel.csv，列 firm_id,year,security,assets,debt,profit,lev,roa，证券代码六位，按公司ID字符串、年份升序。资产总计、负债合计、净利润，后两者分别除以期末资产得 lev、roa。另交 output/stats.csv，按上述末五列顺序逐变量统计，列 variable,count,mean,sd,min,p25,median,p75,max，标准差分母 n−1。证据含字典、筛选日志、缺失诊断和复算说明。',dict(rows=len(panel),firms=panel.firm_id.nunique(),lev_mean=panel.lev.mean(),roa_mean=panel.roa.mean()),'完整分析数据交付','键、样本、变量和统计表逐项一致|解释口径选择、偏差与复算路径')
for no,files in [(99,['keys']),(100,['panel','stats'])]:
 tasks[key(no)]['outputs']['tables']=['output/'+f+'.csv' for f in files]
assert len(tasks)==100
for i,(k,t) in enumerate(tasks.items(),1):
 r=review[i-1];assert r['id']==k and len(r['checks'])==2
 j=next(j for j,g in enumerate(groups) if i in g)
 r['module']=f'B{j+1:02} '+modules[j]
 r['origin']=k if i<=50 else '新增'
 r['kind']='诊断纠错' if i in diag else '研究判断' if i in judge else '明确执行'
 if i in [89,90,91,100]:t['rules'].append('分位点按升序从0计，在(n−1)p处线性插值。')
 if any('number' in str(x) for x in t['schema']['properties'].values()) or i==100:t['rules'].append('不提前舍入，金额可保留2位小数，其他统计量可保留4位；比率用小数。')
 if i in [51,53,65]:t['rules'].append('字段请按实际列名原样填写。')
 if i in [19,23,29,40,43,44,50]:t['scope']+=' 本题以证券为观测主体，企业数按证券代码计。'
 if i in (68,69,70,71,72,73):t['deliver']+=' 将插补标识与原值保留在复算代码中。'
 if i in (95,96,97,99):t['scope']='2015—2025 年，基本信息取各年12月31日快照，涉及资产表时取同日合并记录，按证券及日期匹配，公司年度以公司ID和年份识别。'
 if i==77:t['deliver']+=' 市值字段请依据数据说明核对计价单位。'
 if i==83:t['rules']=['不提前舍入，反推股数均值可保留4位小数。']
 if i==65:t['scope']='2015—2025 年年末合并财报与逐月交易数据。'
 if i==100:t['scope']='2015—2025 年，财务数据取12月31日合并报表，基本信息取同日快照，统计单位为公司年度。'
 for name,prop in t['schema']['properties'].items():
  unit=prop.get('items',prop)
  if unit['type']=='number':
   money=i in [25,38,39,40,41,43,44,46,50,55,56,62,63,67,68,69,70,71,72,73,75,77,79,90,91,98] or name=='assets_mean'
   unit['x-decimals']=2 if money else 4
   if i in (80,84):
    unit['x-decimals']=8
    t['rules'][-1]='小数收益差很小，请保留至少8位小数，不提前舍入。'
 if i<=50:r['origin']='DEV02 '+k
from scope_rules import revise
revise(tasks)
for r in review:
 i=int(r['id'][1:])
 if i in (13,14,15,16,17,18,22,26,27,34,35,39,40):
  r['checks'][-1]+='；'+tasks[r['id']]['rules'][-1]
dump(base/'tasks.json',tasks);dump(base/'packs.json',packs);dump(p/'gold.json',gold);dump(p/'review.json',review)
dump(p/'hashes.json',{f.name:sha(f) for f in d.iterdir() if f.is_file()})
spec=tasks['Q01']['instruction']
items=[dict(id=r['id'],module=r['module'],question=full(tasks[r['id']]),points=[r['kind']+' · '+r['goal'],*r['checks'],'题源 · '+r['origin']+' / '+tasks[r['id']]['pack']]) for r in review]
h=read(seed/'review.template')
h=h[:h.index('const data=')]+'const data='+json.dumps(items,ensure_ascii=False)+", version='"+sha(base/'tasks.json')[:16]+"',key='dev03-review-'+version,$=id=>document.getElementById(id);\n"+h[h.index('const el='):]
h=h.replace('!==50','!==data.length').replace('DEV02','DEV03').replace('题源 · DEV03 Q','题源 · DEV02 Q').replace('50 题','100 题').replace('/ 50','/ 100').replace('max="50"','max="100"').replace('M 月交易与财报','M 月交易与财报 · D 月交易')
(base/'DEV03_题目审阅.html').write_text(h,'utf8')
(base/'题目索引.md').write_text('# DEV03 第一层开发集\n\n'+spec+'\n\n'+'\n\n'.join('## '+x['id']+' · '+x['module']+'\n\n'+x['question'] for x in items),'utf8')
(p/'量规.md').write_text('# DEV03\n\n逐字段核验客观部分。每题两个人工项各1分，允许不同合理方案，需证据支持、计算与声明一致。人工检查代码复算、图表和数据来源。全部文件及客观项通过、两项均满分且复算通过方可整题通过。\n\n'+'\n\n'.join(r['id']+' '+r['kind']+' · '+' / '.join(r['checks']) for r in review),'utf8')
print(Counter(r['kind'] for r in review),gold['Q100'])
