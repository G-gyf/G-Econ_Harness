"""Use the actual module so temporary historical rules reach the task builder."""
import sys
import run
from evaluator.dev03 import compact
sys.modules[__name__] = compact
