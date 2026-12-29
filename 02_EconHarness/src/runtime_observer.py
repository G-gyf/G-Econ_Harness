"""Bounded observation inside a benchmark child. No model, files or grader access."""
import ast
import hashlib
import sys
import time
import weakref
import frame_audit

# Summary fields are numeric only. Never serialize labels, source, row IDs or values.
MAX_ROWS=100000
MAX_EVENTS=12
MAX_VISITS=48
MAX_SECONDS=.35
NAME='_econ_observe_runtime_194'
REDUCE={'mean','sum','count','std','median','min','max'}
PERIOD={'shift':'lag','diff':'difference','pct_change':'growth'}
ISSUER=('firm_id','company_id','entity_id','issuer_id','company','issuer','企业ID','公司ID')
SECURITY=('stock_code','ticker','security_id','stock','证券代码','股票代码')
YEAR=('year','yr','年份','年度')
RELEASE=('available_at','published_at','released_at','released','release_date','announcement_date','公告日','发布日期','披露日')
CUTOFF=('decision_at','as_of','asof','cutoff','forecast_at','prediction_date','决策日','预测日')

def chain(node):
    """Follow only the receiver chain, never execute an operand again."""
    while isinstance(node,(ast.Call,ast.Subscript,ast.Attribute)):
        yield node
        node=node.func if isinstance(node,ast.Call) else node.value
    yield node

def literal(node):
    return node.value if isinstance(node,ast.Constant) and type(node.value) in (str,int) else None

def describe(receiver):
    base=''
    group=None
    period=None
    clipped=False
    for node in chain(receiver):
        if isinstance(node,ast.Name):
            base=node.id
        if not isinstance(node,ast.Call) or not isinstance(node.func,ast.Attribute):
            continue
        method=node.func.attr
        if method=='groupby':
            key=node.args[0] if node.args else next((k.value for k in node.keywords if k.arg=='by'),None)
            group=literal(key)
            if isinstance(key,(ast.List,ast.Tuple)):
                group=tuple(literal(x) for x in key.elts)
        if method in PERIOD:
            if period or any(k.arg in ('freq','axis','fill_value') for k in node.keywords):
                period=False
                break
            n=node.args[0] if node.args else next((k.value for k in node.keywords if k.arg=='periods'),None)
            period=(PERIOD[method],1 if n is None else literal(n),node.lineno)
        if method=='clip':
            clipped=True
    return base,group,period,clipped

class Instrument(ast.NodeTransformer):
    def __init__(self,topics):
        self.topics=topics
        self.sites=[]
    def visit_FunctionDef(self,node):
        if node.name in ('audit_frame','export_result','_split_declared_codes'):
            return node
        return self.generic_visit(node)
    def visit_Call(self,node):
        if not isinstance(node.func,ast.Attribute):
            return self.generic_visit(node)
        method=node.func.attr
        before=method in REDUCE and self.topics.intersection(('prediction','sample','time','tails'))
        after=((method=='fit' and 'sample' in self.topics) or (method=='groupby' and 'identity' in self.topics)
               or (method=='clip' and 'tails' in self.topics))
        if not (before or after) or len(self.sites)>=96:
            return self.generic_visit(node)
        receiver=node.func.value if before else node
        base,group,period,clipped=describe(receiver)
        if before and not self.topics.intersection(('prediction','sample')) and not (
                'time' in self.topics and period):
            return self.generic_visit(node)
        idx=len(self.sites)
        self.sites.append((method,node.lineno,base,group,period,clipped))
        self.generic_visit(node)
        value=node.func.value if before else node
        wrapped=ast.copy_location(ast.Call(func=ast.Name(id=NAME,ctx=ast.Load()),
                                          args=[value,ast.Constant(value=idx)],keywords=[]),value)
        if before:
            node.func.value=wrapped
            return node
        return wrapped

def column(df,names):
    matches=[key for key in names if key in df.columns]
    return matches[0] if len(matches)==1 else None

class Recorder:
    def __init__(self,topics,sites,settings):
        self.topics=topics
        self.settings=settings
        self.sites=sites
        self.events=[]
        self.elapsed=0.
        self.rows=self.visits=self.skipped=0
        self.limited=False
        self.samples={}
    def emit(self,kind,line,n,flag=False,**stats):
        if len(self.events)<MAX_EVENTS:
            self.events.append(dict(kind=kind,line=line,n=int(n),flag=bool(flag),**stats))
        else:
            self.limited=True
    def __call__(self,value,idx):
        if self.limited:
            return value
        if self.visits>=MAX_VISITS or self.elapsed>=MAX_SECONDS or len(self.events)>=MAX_EVENTS:
            self.limited=True
            return value
        self.visits+=1
        start=time.perf_counter()
        try:
            pd=sys.modules.get('pandas')
            if pd is None:
                return value
            method,line,base,group,period,clipped=self.sites[idx]
            if method=='fit':
                if type(value).__module__.startswith('statsmodels.'):
                    data=value.model.data
                    labels=data.row_labels
                    if labels is not None and self.reserve(len(labels)):
                        self.members(pd,labels,None,line,'fit')
                return value
            if method=='groupby':
                if type(value).__module__.startswith('pandas.core.groupby.') and type(value.obj) is pd.DataFrame:
                    self.identity(value.obj,group,line)
                return value
            if type(value) is not pd.Series or not self.reserve(len(value)):
                return value
            caller=sys._getframe(1)
            frame=caller.f_locals.get(base)
            if frame is None:
                frame=caller.f_globals.get(base)
            del caller
            if type(frame) is not pd.DataFrame or not frame.columns.is_unique or len(frame)>MAX_ROWS:
                return value
            if not frame.index.is_unique or not value.index.is_unique or value.name not in frame.columns:
                return value
            cols=[value.name]
            if 'prediction' in self.topics:
                cols.extend(k for k in RELEASE+CUTOFF if k in frame)
            if period and 'time' in self.topics:
                cols.extend(k for k in YEAR+ISSUER if k in frame)
                cols.extend(group if isinstance(group,tuple) else ([group] if group else []))
            aligned=frame.loc[value.index,list(dict.fromkeys(cols))]
            if period and 'time' in self.topics:
                self.annual(frame,aligned,value,period,group)
            if method=='clip':
                raw=aligned[value.name]
                changed=int((raw.ne(value)&raw.notna()&value.notna()).sum())
                self.emit('tails',line,len(value),changed=changed,
                          missing_delta=int(value.isna().sum()-raw.isna().sum()))
            if self.topics.intersection(('sample','prediction')) and aligned[value.name].equals(value):
                used=aligned.loc[value.notna()]
                if 'prediction' in self.topics:
                    self.release(used,line)
                if 'sample' in self.topics:
                    self.members(pd,used.index,frame,line,'series')
        except Exception:
            # Observation failure must not change the program or retry its operations.
            self.skipped+=1
        finally:
            self.elapsed+=time.perf_counter()-start
        return value
    def reserve(self,n):
        if n<=0:
            return False
        if n>MAX_ROWS or self.rows+n>2*MAX_ROWS:
            self.skipped+=1
            return False
        self.rows+=n
        return True
    def release(self,used,line):
        a=column(used,RELEASE)
        b=column(used,CUTOFF)
        strict=False
        if a and not any(k in used for k in CUTOFF) and 'before_day' in self.settings:
            if not used[a].astype('string').str.fullmatch(r'[0-9]{1,5}').all():
                return
            used=used.assign(_cutoff=self.settings['before_day'])
            b='_cutoff'
            strict=True
        if a and b:
            result=frame_audit.check('prediction',used,released=a,cutoff=b,inclusive=not strict)
            if 'future' in result:
                self.emit('prediction',line,len(used),result['errors']>0,future=result['future'],
                          equal=result['equal'],unknown=result['unverified'],strict=int(strict))
    def members(self,pd,index,frame,line,origin):
        if not len(index) or not index.is_unique:
            return
        if frame is None and isinstance(index,pd.RangeIndex):
            return
        if index.to_frame(index=False).isna().any().any():
            return
        hashes=pd.util.hash_pandas_object(index,index=False).to_numpy()
        token=hashlib.sha256(hashes[hashes.argsort()].tobytes()).digest()
        key=(origin,id(frame))
        prior=self.samples.get(key)
        if prior is not None and (frame is None or prior[0]() is frame):
            self.emit('sample',line,len(index),prior[1]!=token,compared_line=prior[2],previous_n=prior[3])
        else:
            self.samples[key]=(weakref.ref(frame) if frame is not None else None,token,line,len(index))
            self.emit('sample',line,len(index),compared_line=0,previous_n=0)
    def identity(self,frame,group,line):
        if not isinstance(group,str) or group not in ISSUER+SECURITY or not self.reserve(len(frame)):
            return
        firm=column(frame,ISSUER)
        stock=column(frame,SECURITY)
        if not firm or not stock:
            return
        ambiguous=int((frame.groupby(stock)[firm].nunique()>1).sum())
        self.emit('identity',line,len(frame),group==stock and ambiguous>0,
                  by_security=int(group==stock),reused=ambiguous)
    def annual(self,frame,aligned,values,period,group):
        method,n,line=period
        year=column(frame,YEAR)
        keys=list(group) if isinstance(group,tuple) else [group or column(frame,ISSUER)]
        if not year or not all(isinstance(k,str) and k in frame for k in keys) or values.name in keys+[year]:
            return
        if '_observed' in frame or not self.reserve(len(frame)):
            return
        used=aligned[keys+[year]].assign(_observed=values)
        result=frame_audit.check('time',used,frame[keys+[year,values.name]],keys=keys,year=year,value=values.name,
                                 result='_observed',periods=n,method=method)
        if result['level']=='FAIL' or (result['level']=='PASS' and values.notna().any()):
            self.emit('time',line,len(values),result['errors']>0,errors=result['errors'],
                      gaps=result['missing_year'])
    def report(self):
        return dict(events=self.events,visits=self.visits,skipped=self.skipped,limited=self.limited,
                    rows=self.rows,ms=round(self.elapsed*1000,3))

def prepare(source,filename,topics,settings=None):
    """Return a compiled in-memory copy only. Never rewrite the saved analysis."""
    original=compile(source,filename,'exec')
    if not topics or len(source)>512000:
        return original,None
    try:
        tree=ast.parse(source,filename)
        if any(isinstance(node,ast.Name) and node.id==NAME for node in ast.walk(tree)):
            return original,None
        transform=Instrument(set(topics))
        transform.visit(tree)
        if transform.sites:
            return compile(ast.fix_missing_locations(tree),filename,'exec'),Recorder(set(topics),transform.sites,settings or {})
    except (ValueError,TypeError,SyntaxError,OverflowError,RecursionError):
        pass
    return original,None
