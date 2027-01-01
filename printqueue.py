"""Replay a shared daily plot capacity against independently booked file-processing slots.

Within each package, allocate a serial processing slot per PDF followed by
any dissent time. Separate packages have separate processing streams. The
plot machine can mix sheets of two pending bundles on the same day. With all
sheets available at day zero, earliest slot first is exact for these deadlines.
"""
from dataclasses import dataclass
from datetime import timedelta
import math


@dataclass(frozen=True)
class Plot:
    package:str
    file:int
    count:int
    start:int
    end:int


def schedule(jobs,per_day):
    if not (int(per_day)==per_day and per_day>=1):raise ValueError('whole daily throughput')
    booked={}
    for task in jobs:
        if (type(task.count) is not int or task.count<=0 or type(task.start) is not int or
            type(task.end) is not int or task.start<0 or task.end<task.start):
            raise ValueError('invalid issue slot')
        if task.start<booked.get(task.package,0):raise ValueError('overlapping file slots')
        booked[task.package]=task.end
    total=0
    release=[]
    for job in sorted(jobs,key=lambda t:(t.start,t.package,t.file)):
        total+=job.count
        done=math.ceil(total/per_day)
        release.append((job,total,done,int(job.start*per_day-total)))
    return release


def summary(p,selection):
    if len(selection)<2:return []
    tasks=[]
    for b,_ in selection:
        dissent=sum(c.optional and c.name not in b.accept for c in b.group.comments)
        finish=b.facts['production_days']-dissent*p.ndays
        for i,grp in enumerate(b.files,1):
            start=finish-(len(b.files)-i+1)*p.bdays
            tasks.append(Plot(b.group.name,i,len(grp),start,start+p.bdays))
    slots=schedule(tasks,p.speed)
    earliest=min(r[-1] for r in slots)
    rows=[]
    def day(k):return (p.start+timedelta(days=k)).isoformat()
    for task,total,done,margin in slots:
        rows.append(f'|{task.package} / {task.file}|{task.count}|{total}|{day(done)}|{day(task.start)}|{day(task.end)}|{margin:+d}|')
    finding=(f'The tightest handoff has {earliest} spare sheet slots. ' if earliest>=0 else
        f'The shared queue misses a handoff by {-earliest} sheets. Rebook before relying on these dates. ')
    handoff=day(max(b.facts['production_days'] for b,_ in selection))
    return ['## One transmittal and the shared plot queue',
         f'CO paragraph 6 calls for one transmittal. Stage the combined package on {handoff}. '
         f'To test capacity, assign all sheets to one team at {p.speed:g} per calendar day. '
         'Plot in order of the file processing start times below. A day may include sheets from two files. '
         'Each package books its own processing stream, one file at a time, then reserves any dissent time. '
         'Processing of a complete file can overlap production for another file. Confirm staffing before release.',
         '|Package / PDF|Sheets|Cumulative|Plotted by|Process from|Until|Spare slots|\n|---|---:|---:|---|---|---|---:|\n'+'\n'.join(rows),
         finding+'Spare slots compare the cumulative sheet count with capacity through each processing start. '
         'Dates are elapsed-day boundaries. Obtain the required backchecks before the corresponding public issue.']
