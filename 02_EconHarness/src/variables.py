"""Shared calculation for runtime and standalone script generation."""

def _derive(table,variable,method,zero,missing,formula=None,column=None,entity=None,year=None,periods=1):
    import ast
    import pandas as pd
    import numpy as np
    if not isinstance(variable,str) or not variable.strip() or variable in table:
        raise ValueError('choose a nonempty new variable name')
    if zero not in ('na','error') or missing not in ('na','error'):
        raise ValueError('zero and missing must be na or error')
    data=table.reset_index(drop=True)
    zero_rows=pd.Series(False,index=data.index)
    inputs=[]
    facts={}

    def numeric(key):
        if not isinstance(key,str) or key not in data:
            raise ValueError('unknown field '+str(key))
        if key not in inputs:
            inputs.append(key)
        values=pd.to_numeric(data[key],errors='raise').astype('float64')
        if not np.isfinite(values.dropna()).all():
            raise ValueError('non-finite input')
        return values

    def divide(x,y):
        mask=y.eq(0)
        zero_rows.loc[mask]=True
        if zero=='error' and mask.any():
            raise ValueError('zero denominator')
        return x/y.mask(mask)

    def evaluate(node):
        if isinstance(node,ast.Name):
            return numeric(node.id)
        if isinstance(node,ast.Constant) and type(node.value) in (int,float):
            return pd.Series(float(node.value),index=data.index)
        if isinstance(node,ast.UnaryOp) and isinstance(node.op,(ast.USub,ast.UAdd)):
            x=evaluate(node.operand)
            return -x if isinstance(node.op,ast.USub) else x
        if isinstance(node,ast.BinOp):
            x,y=evaluate(node.left),evaluate(node.right)
            if isinstance(node.op,ast.Add):
                return x+y
            if isinstance(node.op,ast.Sub):
                return x-y
            if isinstance(node.op,ast.Mult):
                return x*y
            if isinstance(node.op,ast.Div):
                return divide(x,y)
        raise ValueError('only field names, numeric constants, parentheses and + - * / allowed')

    if method=='formula':
        tree=ast.parse(formula,mode='eval')
        if len(list(ast.walk(tree)))>128:
            raise ValueError('formula too long')
        result=evaluate(tree.body)
    else:
        if type(periods)!=int or not 1<=periods<=9999:
            raise ValueError('periods must be a positive integer up to 9999')
        if not isinstance(entity,list) or not entity or len(set(entity+[year]))!=len(entity)+1:
            raise ValueError('entity must be a list of distinct ID columns excluding year')
        ids=data[entity].astype('string')
        if ids.isna().any().any() or any(ids[k].str.strip().eq('').any() for k in entity):
            raise ValueError('missing entity key')
        years=numeric(year)
        if years.isna().any() or not years.between(1,9999).all() or (years%1!=0).any():
            raise ValueError('invalid calendar year')
        years=years.astype('int64')
        idx=pd.MultiIndex.from_arrays([ids[k] for k in entity]+[years])
        if idx.has_duplicates:
            raise ValueError('duplicate entity-year')
        x=numeric(column)
        direction=1 if method=='lead' else -1
        lookup=pd.MultiIndex.from_arrays([ids[k] for k in entity]+[years+direction*periods])
        shifted=pd.Series(x.to_numpy(),index=idx).reindex(lookup).reset_index(drop=True)
        absent=~lookup.isin(idx)
        facts.update(no_target_year=int(absent.sum()),target_value_missing=int(shifted.isna().sum()-absent.sum()))
        if method in ('lag','lead'):
            result=shifted
        elif method=='difference':
            result=x-shifted
        elif method=='growth':
            result=divide(x,shifted)-1
        else:
            raise ValueError('method must be lag, lead, difference or growth')
    if not np.isfinite(result.dropna()).all():
        raise ValueError('non-finite result')
    missing_rows=result.isna() & ~zero_rows
    if method=='formula':
        for key in inputs:
            missing_rows |= data[key].isna()
    elif method in ('growth','difference'):
        missing_rows |= x.isna()
    if missing=='error' and missing_rows.any():
        raise ValueError('missing result including absent target year')
    out=table.copy()
    out[variable]=result.to_numpy()
    return out,dict(facts,inputs=inputs,zero_rows=int(zero_rows.sum()),
                    missing_results=int(result.isna().sum()),valid=int(result.notna().sum()))

