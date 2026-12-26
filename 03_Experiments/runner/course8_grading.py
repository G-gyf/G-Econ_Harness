"""Select the current scorer here, independently of the execution controller."""
import judge26, judge27, judge271, judge272, judge28

CURRENT = judge28
ENGINES = {module.VERSION:module for module in (judge26,judge27,judge271,judge272,CURRENT)}
VERSION = CURRENT.VERSION
score = CURRENT.score
