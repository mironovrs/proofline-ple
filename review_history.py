"""Reconcile prior decisions with a new export by full identifier and dated state."""
from dataclasses import dataclass
from datetime import date
import re


@dataclass(frozen=True)
class Decision:
    day: date
    phase: str
    state: str

    @property
    def held(self):
        return self.state=='elevated'

    def basis(self):
        if not self.held:
            return ''
        return (f'This same review ID was closed after elevation on {self.day} in {self.phase}. '
                'No subsequent reopening is documented. Retain the closure and request an explicit '
                'decision before directing new work.')


def resolve(key, history):
    if not key:
        raise ValueError('empty review reference')
    ident = re.compile(r'(?<![\w-])'+re.escape(key)+r'(?![\w-])',re.I)
    events = {}
    for entry in history:
        if not ident.search(entry.get('CHECKLIST_ITEM','')):
            continue
        description=' '.join(entry.get('NOTE','').lower().split())
        flag=entry.get('RESULT','').strip().upper()
        kind=''
        hold=re.search(r'\b(?:never|not(?: been)?) re[- ]?opened\b',description)
        elevated=(re.search(r'\belevat(?:ed|ion)\b',description) and
                  not re.search(r'\b(?:never|no|not|without) (?:been )?elevat(?:ed|ion)\b',description))
        if flag=='CLOSED' and elevated and hold:
            kind='elevated'
        elif flag in ('OPEN','REOPENED') and not hold and (
                flag=='REOPENED' or re.search(r'\bre[- ]?opened\b',description)):
            kind='released'
        if not kind:
            continue
        day=date.fromisoformat(entry['DATE'])
        new=Decision(day,entry['REVIEW_PHASE'],kind)
        if events.setdefault(day,new)!=new:
            raise ValueError('ambiguous checklist history for '+key)
    return events[max(events)] if events else None


def audit_voids(groups, exclusions):
    """The machine-readable summary and the resolved review record must have identical grounds."""
    expected={c.name:c.reason for group in groups for c in group.comments if c.reason}
    if not isinstance(exclusions,list) or len(exclusions)!=len(expected):
        raise ValueError('omitted or repeated review exclusion')
    if {r['comment_id']:r['reason'] for r in exclusions}!=expected:
        raise ValueError('review grounds inconsistent')
