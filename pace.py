"""Observe a solver's available budget and repeated, unchanged evidence.

No action is replayed, suppressed or classified as a success here. In particular
a repeated application request is outside the scope of the search monitor.
"""
from collections import deque
from hashlib import sha256
import json
import math


READS={'read_file','search_records','inspect_record','compare_units','reconcile_tables','mcp_find','recall_reading'}


def fraction(spent,limit,turns,start,left,margin):
    # The reserve is for the final message. Finishing the files must be earlier.
    used=max(0.,spent/max(1,limit),turns/480.)
    if (start is not None and left is not None and math.isfinite(start) and math.isfinite(left)
            and start>0):
        horizon=max(1.,start-min(max(0.,margin),start*.25))
        used=max(used,(start-left)/horizon)
    return min(1.,used)


def evidence_key(name,args,result):
    if not isinstance(result,str):return None
    # Successful shell work can have side effects even with repeated stdout.
    if name not in READS and not (name in ('bash','write_file','edit_file','workbench','build_package')
            and result.startswith(('error:','Archive attempt failed.','Workbench error.','exit code '))
            and not result.startswith('exit code 0\n')):
        return None
    if ' (timed out)' in result[:64]:return None
    digest=sha256(json.dumps([name,args],sort_keys=True,ensure_ascii=True).encode())
    digest.update(b'\x00')
    digest.update(result.encode('utf-8','surrogatepass'))
    return digest.digest()


class Monitor:
    def __init__(self):
        self.recent=deque(maxlen=12)
        self.signalled=0
        self.quiet=0

    def observe(self,name,args,result):
        mark=evidence_key(name,args,result)
        if self.quiet:self.quiet-=1
        if mark is None:
            self.recent.clear()
            return 0
        self.recent.append(mark)
        if self.quiet or self.signalled>=3:return 0
        history=list(self.recent)
        for period in (1,2,3,4):
            length=3*period
            if len(history)>=length and history[-length:]==history[-period:]*3:
                self.signalled+=1
                self.quiet=8
                self.recent.clear()
                return period
        return 0


def note(period,archive):
    message=(f'\nThe same {period}-step sequence has returned the same evidence three times. '
             'Revisit the exact missing fact or error. Try a different source or a smaller independent '
             'calculation. Repeating the same observation adds no evidence. ')
    if archive:
        message+='Check the current archive before revising. For build_package use show to recover the earlier program.'
    return message


def with_state(text,previous,current):
    # Project text can itself contain a string resembling a state header.
    if previous and text.endswith(previous):text=text[:-len(previous)]
    return text+current
