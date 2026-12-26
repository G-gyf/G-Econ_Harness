"""Record changed cells only for the v2.5 evaluator, leaving earlier scores intact."""
from contextvars import ContextVar

capture = ContextVar('tail_evidence', default=None)

def record(mask, correct, confirmed):
    dest = capture.get()
    if dest is not None:
        dest.update(expected=int(mask.sum()), matched=int(correct[mask].sum()),
                    confirmed=bool(confirmed))
