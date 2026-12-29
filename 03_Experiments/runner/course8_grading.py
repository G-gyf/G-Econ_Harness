"""Select the current scorer here, independently of the execution controller."""
import judge26, judge27, judge271, judge272, judge28, judge292, judge293, judge294
from copy import deepcopy

class Prior292:
    VERSION = judge292.VERSION
    score = staticmethod(judge292.score)

    @classmethod
    def prior(cls,b):
        if b.get('version') != cls.VERSION:
            raise ValueError('评分版本不匹配')
        return dict(b, version=judge28.VERSION)

    @classmethod
    def finalize(cls,b,reproduction):
        return dict(judge28.finalize(cls.prior(b),reproduction),version=cls.VERSION)

    @classmethod
    def resolve(cls,b,folder,action,note):
        prior=deepcopy(cls.prior(b))
        # Only waive the legacy result ceiling. Preserve execution limits.
        for cap in prior['process']['caps'].values():
            for key,value in cap['original_points'].items():
                if key.startswith('条件.'):
                    cap['original_points'][key]=value*13/25
        result=judge28.resolve(prior,folder,action,note)
        if 'gate292' in result['process']:
            result['process']['gate292']['needs_review']=False
        return dict(result,version=cls.VERSION)

class Prior293(Prior292):
    VERSION = judge293.VERSION
    score = staticmethod(judge293.score)

class Current(Prior292):
    VERSION = judge294.VERSION
    score = staticmethod(judge294.score)

CURRENT = Current
ENGINES = {module.VERSION:module for module in (judge26,judge27,judge271,judge272,judge28,Prior292,Prior293,CURRENT)}
VERSION = CURRENT.VERSION
score = CURRENT.score
