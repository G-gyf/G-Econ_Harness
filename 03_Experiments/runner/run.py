"""DEV03 compatibility layer. Keep frozen scoring and batch sources byte-identical."""
import sys
from pathlib import Path

RUNNER = Path(__file__).resolve().parent
PROJECT = RUNNER.parents[1]
BENCH = PROJECT / '01_Benchmark'
EVALUATOR = BENCH / 'evaluator/dev03'
sys.path.extend([str(BENCH), str(EVALUATOR)])
from evaluator.dev03.run import *
from evaluator.dev03 import run as scoring

class Locations:
    """Map the first path component of legacy relative names to actual directories."""
    def __init__(self, default, **paths):
        self.default = default
        self.paths = paths

    def __truediv__(self, item):
        key, *rest = Path(item).parts
        return self.paths.get(key, self.default / key).joinpath(*rest)

root = Locations(BENCH, exports=RUNNER.parent/'results', harness=PROJECT/'02_EconHarness/src')
p = Locations(EVALUATOR, reports=RUNNER.parent/'reports',
              **{n: RUNNER/n for n in ('batch.py','usage_cost.py','econ_resume.py','trace.cjs')})
scoring.root = root
