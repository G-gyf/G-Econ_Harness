def full(t):
    out=t['outputs']
    blocks=['研究问题　'+t['question'], '研究范围　'+t['scope'], '交付要求　'+t['deliver']]
    if t['rules']:
        blocks.append('本题约定　'+''.join(t['rules']))
    blocks.extend(['仅将以下顶层字段写入 '+out['answer']+'（UTF-8）　'+t['fields'],
                   '在 '+out['evidence']+' 中用自然语言回答研究问题，说明依据、所用字段和必要假设。引用外部方法资料时注明来源。'])
    if t['code']:
        blocks.append('可复现代码任选一种提交　'+'、'.join(out['analysis']))
    return '\n\n'.join(blocks)
