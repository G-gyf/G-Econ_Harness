import os, json

DSML_END = '</｜｜DSML｜｜ parameter>\n</｜｜DSML｜｜ invoke>\n</｜｜DSML｜｜ calls>'

class ProtocolError(ValueError):
    def __init__(self,message,pos=None):
        super().__init__(message)
        self.pos=pos

def unique_fields(pairs):
    obj=dict(pairs)
    if len(obj)!=len(pairs):
        raise ProtocolError('Duplicate JSON key. Submit one action only.')
    return obj

def _empty_dsml_tail(obj,tail):
    """Only discard fully delimited, unused placeholders after complete Python."""
    import ast, re
    if not isinstance(obj,dict) or obj.get('action')!='run_code':
        return False
    code=obj.get('code')
    if not isinstance(code,str) or not code.strip():
        return False
    end,suffix=DSML_END.split('\n',1)
    tail=tail.replace('\r\n','\n')
    if not tail.endswith(end+'\n'+suffix):
        return False
    parts=tail[:-len('\n'+suffix)].split(end)[:-1]
    allowed={'tool','args','steps','context','datasets','research','plan'}
    seen=set(obj)
    prefix='<｜｜DSML｜｜ parameter name='
    try:
        for index,part in enumerate(parts):
            part=part.strip()
            if not index and not part:
                continue
            if not index and part.startswith(','):
                fragment=part[1:]
            elif index and part.startswith(prefix):
                fragment=part[len(prefix):]
            else:
                return False
            tag=re.fullmatch(r'"([a-z_]+)" string="false">(null|\[\])\}?',fragment) if index else None
            fields=({tag[1]:json.loads(tag[2])} if tag else
                    json.loads('{'+fragment,object_pairs_hook=unique_fields))
            if not fields or not fields.keys() <= allowed or seen.intersection(fields):
                return False
            for key,value in fields.items():
                if value is not None and not (key in ('steps','datasets','research') and value==[]):
                    return False
            seen.update(fields)
        return len(seen)>len(obj) and bool(ast.parse(code).body)
    except (ValueError,SyntaxError,RecursionError,OverflowError):
        return False


def _stage_tail(obj,tail):
    """Recover a complete metadata pair, never discard approval information."""
    import ast,re
    if not isinstance(obj,dict) or obj.get('action')!='run_code' or {'stage','major'} & obj.keys():
        return None
    if not isinstance(obj.get('code'),str):
        return None
    sep='</｜｜DSML｜｜ parameter>\n<｜｜DSML｜｜ parameter name='
    tail=tail.replace('\r\n','\n')
    if not tail.startswith(sep) or not tail.endswith(DSML_END):
        return None
    body=tail[len(sep):-len(DSML_END)]
    pair=re.fullmatch(r'"stage" string="true">([\w.-]{1,64})'+re.escape(sep)+
                      r'"major" string="false">(true|false)',body)
    if not pair:
        pair=re.fullmatch(r'"stage":"([\w.-]{1,64})","major":(true|false)\}',body)
    if not pair:
        return None
    try:
        if not ast.parse(obj['code']).body:
            return None
    except (ValueError,SyntaxError,RecursionError,OverflowError):
        return None
    return dict(stage=pair[1],major=pair[2]=='true')


def parse_action(text,diagnostic=None):
    import re
    raw=text or ''
    text=raw.strip().lstrip(chr(0xfeff)).strip()
    if diagnostic is not None and text!=raw.strip():
        diagnostic['cleanup']='bom'
    fence=re.fullmatch(r"```(?:json)?\s*(.*?)\s*```",text,re.S|re.I)
    if fence:
        text=fence.group(1)
        if diagnostic is not None:
            diagnostic['cleanup']='markdown'
    offset=raw.find(text)
    try:
        decoder=json.JSONDecoder(object_pairs_hook=unique_fields)
        obj,end=decoder.raw_decode(text)
        tail=text[end:].strip()
        if tail.startswith('{') and isinstance(obj,dict):
            # Never enqueue a second action against stale state.
            while tail.startswith('{'):
                other,n=decoder.raw_decode(tail)
                if json.dumps(other,sort_keys=True)!=json.dumps(obj,sort_keys=True):
                    raise ProtocolError('Different actions in one reply. Send only the next action.',offset+text.find(tail))
                tail=tail[n:].strip()
            if diagnostic is not None:
                diagnostic['cleanup']='duplicate_action'
        metadata=_stage_tail(obj,tail) if tail else None
        if metadata:
            obj.update(metadata)
            if diagnostic is not None:
                diagnostic['cleanup']='stage_metadata'
        elif tail and _empty_dsml_tail(obj,tail):
            if diagnostic is not None:
                diagnostic['cleanup']='dsml_empty_params'
        elif tail:
            if tail not in ('```','。',';',DSML_END):
                raise json.JSONDecodeError('Extra data',text,end+len(text[end:])-len(text[end:].lstrip()))
            if diagnostic is not None:
                diagnostic['cleanup']='dsml_end' if tail==DSML_END else 'trailing_marker'
    except json.JSONDecodeError as e:
        raise ProtocolError('Invalid JSON: '+e.msg+'. Return exactly ONE JSON object, no Markdown or extra actions. Escape newlines in code.',offset+e.pos) from e
    if not isinstance(obj,dict) or obj.get('action') not in ('call_tool','execute_plan','run_code','patch_code','restore_code','finish','update_plan','request_approval','report_blocker'):
        raise ProtocolError('Expected one JSON object with valid action')
    if 'major' in obj and type(obj['major']) is not bool:
        raise ProtocolError('major must be a JSON boolean')
    if 'stage' in obj and (not isinstance(obj['stage'],str) or not obj['stage'].strip()):
        raise ProtocolError('stage must be a nonempty string')
    if obj['action']=='run_code' and (not isinstance(obj.get('code'),str) or not obj['code'].strip()):
        raise ProtocolError('run_code requires a complete nonempty code string')
    if obj['action'] in ('execute_plan','call_tool'):
        from study_flow import normalize
        obj=normalize(obj)
        steps=obj.get('steps') if obj['action']=='execute_plan' else [obj]
        if not isinstance(steps,list) or not steps:
            raise ProtocolError('execute_plan requires a nonempty steps array')
        for i,step in enumerate(steps):
            if (not isinstance(step,dict) or not isinstance(step.get('tool'),str)
                    or not step['tool'].strip() or not isinstance(step.get('args',{}),dict)):
                raise ProtocolError(f'Step {i} needs a tool name and args object')
    return obj

def system_prompt(actions=True,retry=0):
    if not actions:
        return ('仅在当前目录处理本题，禁止联网或访问上级目录。仅返回 JSON 对象。'
                '每轮提交完整可独立复算的 Python 程序 {"code":"..."}，'
                '运行目录含 data 和 output。程序必须生成所需答案和依据。'
                '程序将保存为指定复算文件。根据错误修订，避免重复探索。')
    protocol=(
        '仅在当前目录工作，禁止联网或访问上级目录。每轮仅返回一个纯文本 JSON 对象，含 action、stage、major，'
        '不拼接、不用 XML、DSML 或原生工具调用。阶段名保持稳定，重大决定 major=true。'
        'M0 自主执行，M2 每阶段先 update_plan。update_plan 或 request_approval 提供 plan。'
        'call_tool 只用 tools 内的 tool 和 args。execute_plan 用 steps 数组，每步含 tool,args,id,depends_on（前序 id 列表）。'
        '仅查表头用 headers(file,可选 sheet、offset)，多表可合并一次请求。行数用 profile，缺失率用 fields。'
        '复用 history、recent、observations 中已核实的结果，只补会影响结论的信息。'
        '表头、字典与实际取值可在计算程序中一并核验。依据足够时直接完成计算、验证与交付，避免逐步打印大表。'
        '自主选方法，无专用工具可自行编程。将阶段和重大标记置于代码前，如 {"action":"run_code","stage":"main","major":false,"code":"完整 Python"}，不能作为工具名。'
        '每次在新目录执行，读取 data，同一计算生成 output/answer.json 和 output/evidence.md，系统保存 output/analysis.py。'
        '证据区分字典与取数文件，列出关键假设、验证结果、局限和未验证项。核对币种、单位、倍率，复查零样本和异常连接。'
        '历史运算核对目标和来源的样本、频率与日期，按题意执行，扩展范围须有依据。'
        '关键金额、派生变量及重要样本和决策随 run_code、update_plan 或 execute_plan 顶层附 research（批量工具全部成功才登记），例如'
        '[{"kind":"variable","name":"变量名","definition":"表、字段、字典原名、单位、公式","reason":"选择依据"}]。'
        'kind 可为 variable/sample/decision。名称稳定，仅登记新增或变更项，字段变更同步修订，观察线索不能代替定义。'
        '按 completion_review 复核，ready 仅表示基础检查通过。无具体问题直接 {"action":"finish"}。'
        '改变数值或样本须有依据，修改附 reason。无法完成用 report_blocker 附 reason。')
    if retry:
        protocol+=' 上轮格式错误。只发一个动作，代码仅放在 code 字符串中，不提前发 finish。'
        if retry>=2:
            protocol+=' 沿用已核实结果，给出最短可执行的下一步。仅在程序成功且交付齐全时 finish。'
    return protocol


def _unique_observations(observations,history):
    """Keep facts not already present in a matching successful tool result."""
    remaining=dict(observations)
    for action in history:
        kind=action.get('action')
        if not remaining:
            break
        if kind not in ('call_tool','execute_plan'):
            continue
        steps=action.get('steps') if kind=='execute_plan' else [action]
        if not isinstance(steps,list):
            continue
        by_id={str(step.get('id',i)):step for i,step in enumerate(steps) if isinstance(step,dict)}
        for item in action.get('result') or []:
            # Failure messages and plan status entries are not step/result pairs.
            if not isinstance(item,(tuple,list)) or len(item)!=2:
                continue
            step=by_id.get(str(item[0]))
            result=item[1]
            if not step or not isinstance(result,dict) or result.get('level')!='PASS':
                continue
            key=json.dumps([step.get('tool'),step.get('args',{})],sort_keys=True,ensure_ascii=False)
            facts={k:v for k,v in result.items() if k not in ('level','cache_hit','repeat')}
            if key in remaining and json.dumps(remaining[key],sort_keys=True)==json.dumps(facts,sort_keys=True):
                del remaining[key]
    return remaining


def action_hints(context):
    """Instructions for capabilities available at the current step."""
    hints=[]
    if context.get('datasets'):
        hints.append('命名数据集用 run_code 的 datasets 列表指定，通过 tables[名称] 访问 DataFrame，勿直接读 frames。')
    if context.get('last_trial'):
        hints.append('inspect_result 只读成功轮次，args 可用 base、part=code/evidence/answer、query。'
                     '局部修改用 patch_code 指定唯一原文 old 和替换文本 new，base 默认最近成功轮，自动重跑。')
    if context.get('candidate_rounds'):
        hints.append('可用 restore_code 指定 candidate_rounds 中的 base 重跑。核对 revision 新旧值，漏写变更依据时补 finish.reason。')
    return hints


def payload(context):
    # Keep the full trace on disk. The most recent result is also sent separately.
    history=context.get('history',[])
    if 'study_state' in context and len(history)>6:
        context=dict(context,history=history[-6:],older_steps=len(history)-6)
        history=context['history']
    if history and context.get('observations'):
        context=dict(context,observations=_unique_observations(context['observations'],history))
    if history and history[-1].get('result')==context.get('recent'):
        context=dict(context,history=history[:-1]+[{k:v for k,v in history[-1].items() if k!='result'}])
    return json.dumps(context,ensure_ascii=False,separators=(',',':'))

class APIError(Exception):
    """Transport errors expose only the type and optional HTTP status."""
    status_code = None


def connection_reason(exc):
    names=[]
    while exc is not None and len(names)<8:
        names.append(type(exc).__name__+('/'+str(exc.errno) if isinstance(getattr(exc,'errno',None),int) else ''))
        exc=exc.__cause__ or exc.__context__
    return ' > '.join(names)

class APIConnectionError(APIError):
    pass


class APITimeoutError(APIConnectionError):
    pass


class APIStatusError(APIError):
    def __init__(self, status_code):
        self.status_code = status_code
        super().__init__(f'DeepSeek HTTP {status_code}')


class DeepSeek:
    def __init__(self, *, transport=None):
        import sys, pathlib
        sys.path.append(str(pathlib.Path(__file__).parent/'.deps'))
        import openai
        # Inject a mock transport only in offline tests. Production uses SDK defaults.
        options = {}
        if transport is not None:
            import httpx
            options['http_client'] = httpx.Client(transport=transport)
        self.client = openai.OpenAI(api_key=os.environ['DEEPSEEK_API_KEY'],
                                    base_url='https://api.deepseek.com',
                                    max_retries=0, **options)
        self.model = 'deepseek-v4-flash'
        self.usage = []

    def chat(self, system, user, remaining):
        """Shared SDK path for the main agent and the independent reviewer."""
        import openai
        if remaining <= 0:
            raise APITimeoutError('budget exhausted')
        try:
            response = self.client.chat.completions.create(
                model=self.model, timeout=min(90,remaining),
                response_format={'type':'json_object'},
                extra_body={'thinking':{'type':'enabled'},'reasoning_effort':'high'},
                messages=[dict(role='system',content=system),dict(role='user',content=user)])
        except openai.APITimeoutError as exc:
            raise APITimeoutError(connection_reason(exc)) from None
        except openai.APIConnectionError as exc:
            raise APIConnectionError(connection_reason(exc)) from None
        except openai.APIStatusError as exc:
            raise APIStatusError(exc.status_code) from None
        except (openai.APIError, ValueError):
            raise APIError('invalid DeepSeek response') from None
        try:
            choice = response.choices[0]
            text = choice.message.content
            usage = response.usage.model_dump() if response.usage is not None else None
            if usage:
                for attr in ('model','created','system_fingerprint'):
                    value=getattr(response,attr,None)
                    if type(value) in (str,int):
                        usage['api_'+attr]=value
            if not isinstance(text,str):
                raise ValueError
            return text,choice.finish_reason,usage
        except (AttributeError,IndexError,ValueError,TypeError):
            raise APIError('invalid DeepSeek response') from None

    def __call__(self, context, remaining):
        actions = getattr(self,'actions',False)
        self.last_response=None
        retry=context.get('protocol_retry',0)
        prompt=system_prompt(actions,retry)
        hints=action_hints(context) if actions else []
        if hints:
            context=dict(context,step_hints=hints)
        user=payload(context)+('\n只输出一个完整 JSON 对象，动作名放在 action 字段。' if actions else '')
        text,finish,usage=self.chat(prompt,user,remaining)
        self.usage.append(usage)
        if actions:
            self.last_response=dict(content=text,finish_reason=finish,retry=retry)
            if finish=='length':
                raise ProtocolError('Truncated response. Return a shorter complete action.')
            return parse_action(text,self.last_response)
        obj=json.loads(text)
        return obj['code']
