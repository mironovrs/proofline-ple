"""Trace from active review source through bid-package dates to the signed handoff."""
from collections import Counter
from datetime import timedelta
import json
import math
import re
import openpyxl
from issue import bundle, reopen
from exports import schedule
from recordset import bounded_package,plain
import issueplan
import issueproof
import printqueue


def history(b,s):
    if not b.amend or s.no not in b.changed:
        return s.rev,''
    previous=[int(line[0]) for line in s.history if line[0].isdigit()]
    current=str(max(previous,default=0)+1)
    row=1 if s.no in b.overflow and b.option==1 else 1+len(s.history)
    return current,row


def sequence(group,tags):
    return ';'.join(k for k in group.order if k in tags)


def work_order(c,group):
    """Translate a markup into an issue action. The markup ID is the primary reference."""
    location=f'{c.sheet} / {c.view}'
    if c.add:
        title=group.all[c.new].title
        return (f'Include {title} on new sheet {c.new}. '
                f'Add a callout at {location} and trace it to the new view.')
    source=plain(c.data['probable_action']).strip(' .')
    verb,_,subject=source.partition(' ')
    verb=verb.casefold()
    obj=re.sub(r'^(?:the|an?|that)\s+','',subject,flags=re.I)
    if verb=='delete':
        old,_,rest=obj.partition(' and ')
        follow='Reconcile all linked references before plotting.'
        if rest:
            if len(re.findall(r'\w+',rest))<=11:
                follow='After removal, '+rest+'.'
            else:
                follow=f'Complete the associated change in markup {c.name}. Check the affected interfaces on the final plot.'
        if len(re.findall(r'\w+',old))<=10:
            return f'Remove {old} at {location}. '+follow
    labels={'revise':'Correct', 'add':'Insert', 'consider':'Adopt the suggested change to'}
    if verb in labels and len(re.findall(r'\w+',obj))<=12:
        return f'{labels[verb]} {obj} at {location}.'
    return (f'Apply the {c.kind.lower()} specified in markup {c.name} at {location}. '
            'Check the revised view against the recorded basis before closing.')


def rate_obligation(key):
    """Describe the accounting unit that a reviewer can independently count."""
    hints={'Re-issue bundle setup':'Count each independently released drawing package once.',
           'Sheet re-issue':'Charge each sheet in the issue, including newly drafted sheets.',
           'Markup incorporation':'Measure the accepted drawing changes in square inches after inset correction.',
           'Added sheet':'Add a single drafting allowance per new sheet to its regular issue cost.',
           'Revision delta and cloud':'Count the marked sheets when issuing an amendment.',
           'Revision block overflow - replace oldest':'Price replacement per full block. Keep the superseded record.',
           'Revision block overflow - spill':'Charge relayout only for congested sheets that continue above a full block.',
           'Added sheet plot size':'Include each additional plot in the file size check.',
           'Non-concurrence documentation':'Allow for the written basis of every documented dissent.',
           'Production throughput':'Round the drawing team duration up to a whole production day.',
           'Bundle processing':'Allow a separate handling interval for each delivery package.',
           'Non-concurrence processing':'Add time for every individual dissent in the issue.',
           'Production start':'Begin drawing production no earlier than the authorized start.'}
    if key not in hints:raise ValueError('unknown production allowance')
    return hints[key]


def register_comments(p,b,reasons):
    g=b.group
    rows=[]
    for c in g.comments:
        changed=set()
        impacted=set()
        action='NOT_APPLICABLE'
        closure='CLOSED_ELEVATED' if c.tombstone else 'VOID'
        resolution=c.reason
        if not c.reason:
            if c.name in b.accept:
                action='CONCUR'
                changed={c.sheet}
                if c.add:changed.add(c.new)
                impacted=c.impacted-changed
                resolution=(work_order(c,g)+
                    (' Backcheck the linked views on '+sequence(g,impacted)+'.' if impacted else ' Recheck the edited view in context.'))
                closure='INCORPORATED'
            else:
                action='NON_CONCUR'
                resolution=reasons.get(c.name,(f'Retain view {c.view} as drawn on {c.sheet}. '
                    'This is a drafting preference without a demonstrated criteria violation. '
                    'Recheck legibility at plot scale and refer any obscured information to the designer.'))
                closure='NON_CONCUR_DOCUMENTED'
                alt=issueplan.evaluate(p,b.group,b.amend,b.accept|{c.name})
                if alt is not None:
                    resolution+=(f' Incorporation with other decisions fixed would add USD {alt.cost-b.cost:,.2f} '
                                f'and change the delay by {alt.facts["delay_days"]-b.facts["delay_days"]:+d} days.')
                else:resolution+=' Incorporation would also break up a complete discipline at the delivery cap.'
        rows.append(dict(PACKAGE=g.name,COMMENT_ID=c.name,AUTHOR=c.author,SIGNIFICANCE=c.significance,
            VALIDITY='VOID' if c.reason else 'VALID',VOID_REASON=c.reason,RESPONSE=action,RESOLUTION=resolution,
            PRIMARY_SHEET=c.sheet,PRIMARY_VIEW=c.view,CHANGE_KIND=c.kind if changed else 'NONE',
            SHEETS_CHANGED=sequence(g,changed),SHEETS_IMPACTED=sequence(g,impacted),CLOSURE=closure))
    return rows


def plan(p,b):
    g=b.group
    seq=b.facts['change_number']
    root=str(p.job)+(f'Amend{seq}' if b.amend else '')
    entries,history_rows,bundles=[],[],[]
    for i,tag in enumerate(g.order,1):
        s=g.all[tag]
        included=s.no in b.changed
        if s.added and not included:continue
        stamp,pos=history(b,s)
        entries.append(dict(PACKAGE=g.name,INDEX_ORDER=len(entries)+1,SHEET_NUMBER=tag,SHEET_NAME=s.title,
            CURRENT_REVISION=stamp,ISSUE_ACTION='ADD' if s.added else ('REPLACE' if included else 'UNCHANGED'),
            IN_THIS_ISSUE='YES' if included else 'NO'))
        if not included:continue
        history_rows.append(dict(PACKAGE=g.name,SHEET_NUMBER=tag,MARK=stamp if b.amend else '',
            DESCRIPTION='EOR DESIGN REVIEW CORRECTIONS' if b.amend else 'PRE-ADVERTISEMENT REISSUE - NO REVISION ENTRY',
            DATE=b.finish.strftime('%b %Y').upper() if b.amend else '',ROW_POSITION=pos,OVERFLOW_OPTION=b.option))
    for j,f in enumerate(b.files,1):
        suffix=f'{j}of{len(b.files)}' if len(b.files)>1 else ''
        for k,s in enumerate(f,1):
            bundles.append(dict(PACKAGE=g.name,BUNDLE_ID=j,BUNDLE_FILE=f'{root}dwg{suffix}.pdf',SHEET_NUMBER=s.no,
                DISCIPLINE_DESIGNATOR=s.prefix,PLOT_PDF_MB=s.size,BUNDLE_SEQ=k))
    return entries,history_rows,bundles


def continuation(p,b):
    g=b.group
    if not b.amend:
        return (f"## {g.name} | {g.src['SOLICITATION_NO']}\n\nCorrections are included in the certified "
                "design ahead of advertisement. No amendment, assigned change number or continuation sheet. "
                "Refresh the index and Document 00 01 15 in the base issue.\n")
    no=b.facts['change_number']
    group=g.all[g.index]
    lines=['# CONTINUATION SHEET',f"{g.name} • {g.src['SOLICITATION_NO']} • AMENDMENT {no} • {b.finish}",
           f'{p.job}Amend{no}.pdf  |  Start on page 2 after SF 30. CO to complete Block 14.',
           '## DRAWINGS:',f'On NAVFAC Drawing No. {group.dwg} ({group.no}), update the DRAWING INDEX by discipline.']
    for add,op in [(True,'ADD'),(False,'REPLACE')]:
        lines.append('**'+op+'** the following drawings in the DRAWING INDEX. Enclose with this Amendment.')
        lines.append('\n'.join(f'- {s.no}   {s.dwg}   {s.title} - '+('ADDED SHEET' if add else 'REPLACED SHEET')
                 for s in b.sheets if s.added==add))
    lines.extend(['## SPECIFICATIONS:', '### DOCUMENT 00 01 15 LIST OF DRAWINGS','#### 1.2 Contract Drawings'])
    for add,op in [(True,'ADD'),(False,'DELETE and REPLACE')]:
        lines.append(op+' the drawings listed below as of '+b.finish.isoformat()+'. Include with this Amendment.')
        lines.append('| DRAWING NO. | REVISION NO. | NAVFAC DWG NO. | TITLE |\n|---|---|---|---|\n'+
            '\n'.join(f'| {s.no} | {history(b,s)[0]} | {s.dwg} | {s.title} |' for s in b.sheets if s.added==add))
    lines.append('Before release, assign the outstanding NAVFAC numbers and obtain the corrected independent checks and seals.')
    return '\n\n'.join(lines)+'\n'


def documents(p):
    groups={'fc':'^fc_', 'cad':'^aec_cad', 'graphics':'^aec_graph', 'bcoes':'^er_415', 'dr':'^er_1110',
            'atr':'^er_1165', 'record':'^erdc_', 'far':'^ecfr_48cfr52', 'f36':'^ecfr_48cfr36',
            'rates':'production_rate_schedule','co':'^co_memo','scope':r'^task\.md$','roster':'reviewer_roster',
            'dates':'^solicitation_schedule'}
    return {k:p.rec.one(v).name for k,v in groups.items()}


def register(p,selection):
    docs=documents(p)
    out=[]
    live=', '.join(b.group.name for b,_ in selection if b.amend)
    affected=' / '.join(b.group.name+' '+sequence(b.group,b.changed) for b,_ in selection)
    comments=' / '.join(b.group.name+' '+', '.join(c.name for c in b.group.comments) for b,_ in selection)
    sets=', '.join(b.group.name for b,_ in selection)
    all_comments=[c for b,_ in selection for c in b.group.comments]
    accepted={c.name for b,_ in selection for c in b.group.comments if c.name in b.accept}
    numbers=', '.join(b.group.name+' '+b.facts['change_number'] for b,_ in selection if b.amend)
    by_id=lambda items:', '.join(c.name for c in items)
    live_sheets=' / '.join(b.group.name+' '+sequence(b.group,b.changed) for b,_ in selection if b.amend)
    valid=[c for c in all_comments if not c.reason]
    advised=[c for c in valid if c.optional]
    declined=[c for c in advised if c.name not in accepted]
    affected_views=', '.join(c.name+' '+c.sheet+'/'+c.view for c in valid if c.name in accepted)
    plots=[s for b,_ in selection for s in b.sheets]
    file_names=', '.join(dict.fromkeys(r['BUNDLE_FILE'] for b,_ in selection for r in plan(p,b)[2]))
    def row(source,ref,text,applies=sets,value='',unit='',resolution='',kind='hard'):
        if not applies: return
        out.append((f'RQ-{1+len(out):03}',docs[source],ref,text,value,unit,kind,applies,resolution or text))
    row('co','7','Apply review policy and record guidance only for the adopted review conventions.',comments,
        resolution='Project-specific adoption. No import of Civil Works scope or as-built deliverables.')
    row('fc','2-5','Check professional responsibility by registered discipline.',affected)
    row('far','52.236-25','Use designers licensed in the field in which they practice.',affected)
    row('f36','36.609-4','Check applicability of professional registration provision.',affected)
    row('fc','3-1.3','Track submitted comments in DrChecks.',comments)
    row('fc','3-1.4','Incorporate accepted comments and resolve technical objections before resubmittal.',comments)
    row('fc','3-1.5','Obtain final approval in each relevant discipline.',affected)
    row('dr','4b','Keep comment responses and closure evidence in DrChecks.',comments,'DrChecks','record',
        'Retain the submitted record, disposition, affected sheets and any previous review history.')
    row('dr','5b','Use the mandated design review system for the project.',comments)
    row('roster','REGISTRATION_FIELD','Compare reviewer scope with the discipline of the affected view.',comments)
    row('roster','REGISTRATION_NO','Route unregistered observations to the discipline lead.',comments)
    row('atr','5.8.1','Manage the formal technical review in DrChecks.',comments,'DrChecks','record',
        'As a traceability check, match active annotation, author, field and date. Refer uncertain records for review.')
    row('atr','5.8.2','Backcheck with the originating reviewer before final closure.',comments,
        resolution='Coordinate an experienced substitute with review management if the reviewer is unavailable.')
    for clause,requirement in [
        ('5.8.3','Require the four submitted components of a complete comment.'),
        ('5.8.3.1','Locate the specific concern in the relevant work product.'),
        ('5.8.3.2','Distinguish a binding design basis from professional opinion.'),
        ('5.8.3.3','Retain the submitted significance level.'),
        ('5.8.3.4','Review the proposed remedy against the affected view.'),
        ('5.8.5','Treat preferences as advice unless a controlling requirement applies.'),
        ('5.8.6','Separate editorial points from technical noncompliance.'),
        ('5.8.7','Keep an explicit response for every submitted concern.'),
        ('5.8.7.1','Record concurrence or non-concurrence for valid observations.'),
        ('5.8.7.2','Write the proposed resolution or the reason for declining a change.'),
        ('5.8.7.3','List the edited sheets and all affected references separately.'),
        ('5.9.1.1','Refer unresolved technical issues for resolution through review management.'),
        ('5.9.1.2','Preserve the closure notation on matters elevated for resolution.')]:
        if clause=='5.8.3':
            row('atr',clause,requirement,comments,4,'parts','Check concern, basis, significance and probable action.')
        elif clause=='5.8.5':
            row('atr',clause,requirement,by_id(advised),'Professional opinion','basis',
                'Compare feasible alternatives and document each dissent. Declined '+(by_id(declined) or 'none')+'.')
        elif clause=='5.8.7.1':
            row('atr',clause,requirement,by_id(valid),'CONCUR / NON_CONCUR','decision',
                f'{len(accepted)} incorporated and {len(declined)} documented dissents, subject to backcheck.')
        elif clause=='5.8.7.3':
            row('atr',clause,requirement,affected_views,'Direct / affected','locations',
                'Keep the initiating view and each transitive dependency separate in the register.')
        elif clause.startswith('5.9.'):
            row('atr',clause,requirement,by_id(c for c in all_comments if c.tombstone or c in declined),
                resolution='Keep closed escalations separate from fresh disagreements. Seek resolution of open disputes.')
        else:row('atr',clause,requirement,comments)
    for code,(colour,role) in enumerate([('Red','DELETION'),('Green','ADDITION'),('Blue','CLARIFICATION')],1):
        examples=by_id(c for c in valid if c.kind==role)
        row('record','Markups, '+str(code),colour+' indicates '+role.lower()+'.',examples,colour,'colour',
            'Check for an independent directive.' if code==3 else 'Read the annotation colour and scope on the current plot.')
    row('graphics','4.2.4.1','Resolve references using the paired view and sheet identifier.',affected_views,
        resolution='Take the transitive reverse closure at view level before collapsing to sheets.')
    for clause,descr in [('4.2.4.2','elevation'),('4.2.4.3','section'),('4.2.4.4','detail')]:
        row('graphics',clause,'Match '+descr+' symbols to the target views.',affected)
    row('cad','2.4.4','Use discipline, type and two-digit sequence in the sheet ID.',affected)
    row('cad','Table 2-3','Order disciplines using their displayed designators.',sets,
        ', '.join(sorted(p.disc,key=p.disc.get)),'sequence','Use the relative table order in each index.')
    row('cad','Table 2-4','Check sheet type against the drawing content and originating symbols.',affected)
    row('cad','2.4.4.1','Assign unique added-sheet designations.',sets,
        resolution='Use the next open number in the appropriate series. Avoid moving an issued number.')
    row('cad','2.4.4.2','Put discipline notes and legends first. Reconcile all cross-references.',sets)
    row('fc','12-3.3.4','Apply the NAVFAC CAD precedence hierarchy.',sets,
        resolution='Chapter 12 first, current DoD A/E/C standards next, NCS last.')
    row('cad','Appendix A','Compare the general annotation revision layer definitions.',live,' / '.join(p.cad_layers),'layers',
        'Subordinate to the specific NAVFAC revision-layer convention.')
    row('fc','12-3.6.1','Separate revision clouds from indicators and notes.',live,' / '.join(p.fc_layers),'layers',
        'Use the Chapter 12 layer convention. Modified objects retain source layers.')
    row('fc','12-3.3.4.1','Preserve the ANSI D plotting format.',affected,'22 x 34','in')
    row('fc','12-3.5.1','Check signed drawing PDF size.',file_names,p.cap,'MB',
        f'Largest planned file {max(sum(s.size for s in file) for b,_ in selection for file in b.files):.2f} MB. Recheck after signing.')
    row('fc','12-3.5.1','Check drawing PDF sheet count.',file_names,p.pages,'sheets',
        f'Most sheets in one file {max(len(file) for b,_ in selection for file in b.files)}. Check the size cap too.')
    row('fc','12-3.5.2','Bookmark disciplines and nested sheets and enable fit-to-page opening.',sets)
    row('fc','12-3.5.2.1','Keep complete discipline groups when splitting PDFs.',affected)
    row('fc','12-3.5.5','Name the final design PDFs by job, drawing type and part number.',file_names,p.job,'work order')
    row('fc','Figure 12-5','Number multi-part final design PDF names consistently.',sets)
    row('fc','12-3.5.6','Include amendment digits in the continuation and attachment names.',live,numbers,'assigned number')
    row('fc','12-3.5.7','Deliver unlocked PDFs.',sets)
    row('fc','12-4.1','Require a checker different from the designer and drafter, and matching discipline seals.',affected,
        resolution='Withhold signature routing on flagged sheets until corrected. Check added sheets at source creation.')
    row('fc','18-1','Classify changes after advertisement and before award as amendments.',live)
    row('fc','18-3','Use the next CO-assigned amendment number with leading zeros.',live,4,'digits')
    row('fc','18-4','Provide the change cost basis to the contracting team.',live)
    row('fc','18-5','Prepare the continuation for attachment to SF 30.',live)
    row('fc','18-5.1','Replace revised sheets in place. Identify additions and replacements in both drawing lists.',live_sheets,
        resolution='Use a common description without printing the change number as a drawing revision.')
    row('fc','Figure 18-1','Follow the DRAWINGS and SPECIFICATIONS sequence and update Document 00 01 15.',live)
    row('graphics','7.1','Use amendment graphics during advertisement only.',sets)
    row('graphics','7.2','Draw medium-weight clouds around the changes.',live_sheets,0.35,'mm',
        'Put a triangle with the next sequential number beside each cloud.')
    row('graphics','7.3','Enter MARK, DESCRIPTION and DATE from the lowest available line upward.',live,'3/32','in')
    row('graphics','7.3','Refer to the revision in a compact description.',live_sheets,'EOR DESIGN REVIEW CORRECTIONS','description',
        resolution='FC 18-5.1 controls. Keep the assigned number on the continuation and off the sheets.')
    row('graphics','7.3','Date the issue by abbreviated month and four-digit year.',live,'MMM YYYY','date')
    row('graphics','7.3','Select one overflow convention across the affected set.',live,p.height,'rows')
    row('graphics','Figure 7-3','Consider replacing the oldest entry and retaining its history outside the plot.',live,1,'option',kind='soft')
    row('graphics','Figure 7-4','Consider continuing into the drawing area and protect occupied space.',live,2,'option',kind='soft')
    row('bcoes','6d','Use qualified technical reviewers.',comments)
    row('bcoes','6e(2)','Allow lead time for final review before advertisement.',sets,p.pre,'calendar days')
    row('bcoes','6e(3)','Require a final backcheck on comment dispositions.',sets)
    row('bcoes','6e(4)','Reserve backcheck time on the advertised corrective issue.',live,p.post,'calendar days')
    row('bcoes','6f','Route evaluation and backcheck through DrChecks.',comments)
    row('bcoes','6g','Start pre-advertisement backcheck in advance. Resolve comments before opening.',sets,p.pre,'calendar days')
    row('bcoes','6h','Escalate disputed comments before closing the review.',comments)
    for b,_ in selection:
        g=b.group
        row('dates','BID_OPENING','Retain the scheduled bid opening as the delay reference.',g.name,str(g.bid),'date')
        row('co','1' if g.live else '2','Respect the change sequence for the specific solicitation.',g.name,
            b.facts['change_number'] or 'None','change')
        if not g.live:row('co','3','Apply the later CO advertisement date.',g.name,str(g.ad),'date','Later signed direction controls the earlier schedule.')
    row('co','4','Charge extension costs on the affected milestone.',sets,f'{p.step:g} d + {p.quad:g} d²','USD')
    row('co','5','Start production no earlier than the authorized date.',sets,str(p.start),'date')
    row('co','6','Transmit all packages together to the contracting officer.',sets,1,'submission',
        f'Include {len(plots)} planned sheets with separate solicitation identifiers. Preserve package milestones.')
    for b,_ in selection:
        g=b.group
        checklist=p.rec.one('review_checklist_'+re.escape(g.name)+r'[.]csv$').name
        for c in g.comments:
            if c.tombstone:
                out.append((f'RQ-{1+len(out):03}',checklist,'CHECKLIST_ITEM',
                    'Check the review history by exact comment identifier.',c.name,'comment','hard',
                    g.name+' '+c.name,c.prior.basis()))
    for text,_,value,unit,note in p.rec.book('production_rate_schedule')['PRODUCTION RATES'][3:]:
        if text and value is not None:row('rates',text,rate_obligation(text),sets,str(value),unit)
    return schedule(p.rec.raw('constraint_register_template'),{'CONSTRAINT REGISTER':out})


def facts(p,selection):
    standards=[
        'FC 1-300-09N Navy and Marine Corps Design Procedures, 17 May 2024, Change 1, 17 April 2025',
        'A/E/C Computer-Aided Design (CAD) Standard, Release 6.2, ERDC/ITL SR-24-3',
        'A/E/C Graphics Standard, Release 2.2, ERDC/ITL SR-23-1',
        'ER 415-1-11 Biddability, Constructibility, Operability, Environmental and Sustainability Reviews, 1 January 2013',
        'ER 1110-1-8159 DrChecks, 1 January 2015',
        'ER 1165-2-217 Review Policy for Civil Works, 1 May 2021 (review conventions adopted by CO)',
        'ERDC/ITL SR-21-6 Record Package Guidance Best Practices (limited review adoption)',
        '48 CFR Part 36 and 52.236-25, Registration of Designers, project eCFR editions']
    rejected=['UFC 1-300-09N 2005 Change 7 - cancelled predecessor of the facilities criteria.',
              'A/E/C CAD Standard Release 6.0, ERDC/ITL TR-12-6 - superseded by the supplied current DoD release.',
              'GSA PBS CAD Standard 2021 - legacy owner guidance for another agency.']
    return dict(packages={b.group.name:b.facts for b,_ in selection},
                governing_standards=standards,rejected_standards=rejected,
                rate_parameters=dict(production_start=str(p.start),sheets_per_day=p.speed,days_per_bundle=p.bdays),
                void_markups=[dict(comment_id=c.name,reason=c.reason) for b,_ in selection
                              for c in b.group.comments if c.reason])


def alternatives_table(p,b):
    trials=[]
    for c in b.group.comments:
        if not c.optional:continue
        alt=issueplan.evaluate(p,b.group,b.amend,b.accept^{c.name})
        flip='Decline' if c.name in b.accept else 'Incorporate'
        if alt is None:
            trials.append(f'|{c.name}|{flip}|Infeasible|—|—|—|')
            continue
        delta=alt.cost-b.cost
        if delta<-.005:raise ValueError('lower cost in adjacent disposition')
        trials.append(f"|{c.name}|{flip}|{len(alt.sheets)-len(b.sheets):+d}|{len(alt.files)-len(b.files):+d}|"
                      f"{alt.facts['delay_days']-b.facts['delay_days']:+d}|{delta:+,.2f}|")
    if not trials:return []
    return ['### What each drafting preference costs',
            'Change one disposition at a time, keeping the issue state and all other responses fixed. '
            'Recompute the union of affected sheets, repack the complete disciplines and apply the delay charge. '
            'All differences are relative to the selected plan. Overlapping changes make the rows nonadditive.',
            '|Review|Alternative|Δ sheets|Δ PDFs|Δ slip (days)|Δ USD|\n|---|---|---:|---:|---:|---:|\n'+'\n'.join(trials)]


def path_table(b):
    examples=issueproof.witnesses(b.group,b.accept)
    if not examples:return []
    items=[f'|{c.name}|{c.sheet}/{c.view}|{c.area:.5f}|{n}|{path}|' for c,n,path in examples]
    return ['### Trace a change on the plot',
            'Read each arrow from a revised view to an incoming callout. Each row gives one route to a '
            'distant dependent sheet. The disposition register records the full set. Distinct views on the '
            'same sheet have separate callers. Shared sheets incur one reissue fee across all comments.',
            '|Review|Source|Area (in²)|Other sheets|Example route|\n|---|---|---:|---:|---|\n'+'\n'.join(items)]


def basis(p,selection,review=''):
    f=facts(p,selection)
    fence=chr(96)*3
    lines=['# Issue basis | Work order '+p.job,fence+'json\n'+json.dumps(f,indent=2,allow_nan=False)+'\n'+fence,
         '## Which layers leave the office',
         f"FC 1-300-09N 12-3.3.4 ranks Chapter 12 above the current DoD A/E/C standards and then the NCS. "
         f"Compare the general layers {' and '.join(p.cad_layers)} in CAD Release 6.2 Appendix A with the NAVFAC "
         f"AutoCAD convention in FC 12-3.6.1. Use {p.fc_layers[0]} for clouds and {p.fc_layers[1]} for symbols "
         "and associated notes. Keep the actual design objects on their existing layers. That provision describes "
         "record work. I apply its explicit revision convention under the CAD hierarchy, without adding record "
         "stamps or converting these bid drawings to as-builts. The CO's limited review adoption does not require that.",
         "## How to reproduce this issue",
         "Join the submitted review ID to the annotation on its active sheet. Check the actual author, reviewer "
         "registration in the affected field, issue date, concern, basis, significance and remedy. Treat lost identity "
         "or timing as a traceability failure even if the export carries a date. Retired submittals, earlier contracts, "
         "PPI records and the fire review are outside this review. Check cross-phase references by full ID. "
         "A new timestamp on the same identifier does not undo a documented hold. Where the checklist expressly "
         "retains an elevated closure, preserve the current submission for backcheck without authorizing the "
         "change. A documented reopening or a separately issued identifier can change that interpretation.",
         "Preserve the distinction between direction and drafting preference under ER 1165-2-217 5.8.5. "
         "Convert red, green and blue marks into deletions, additions and clarifications under the CO's adoption of "
         "SR-21-6. Match caption keys to frame corners. Require the annotation and each callout to fit one "
         "drawing frame. Follow the view symbol and sheet ID together. Trace incoming references until no new views appear. "
         "Reissue each reached sheet once, include explicit additions and refresh the index. No extra markup charge "
         "applies to a sheet touched only through a reference.",
         "For a given drawing set and count of accepted preferences, keep the smallest total markup area. "
         "Other charges are the same for every subsequent decision with those two conditions fixed. Count "
         "the alternatives before merging them. Round the combined production and area charge once to cents, "
         "with half a cent rounded up.",
         f"Pack each complete discipline as a unit into the fewest "
         f"PDFs meeting both {p.cap:g} MB and {p.pages:g} sheets. On each PDF, bookmark disciplines and their sheets, "
         "open to fit, enable thumbnails and leave signing access unlocked. Adapt the combined attachment convention "
         "only as needed to respect the caps in FC 12-3.5.1 and the discipline rule in 12-3.5.2.1.",
         f"From {p.start}, charge the ceiling of sheets divided by {p.speed:g}, then {p.bdays:g} calendar days per "
         f"bundle and {p.ndays:g} per documented dissent. Dates denote boundaries of elapsed days. Finish review before "
         "the bid-opening event. The bid may proceed on the cleared date only after signoff. A slip of d calendar "
         f"days adds {p.step:g}d + {p.quad:g}d² USD under CO direction.",
         "ER 415-1-11 6e(3) and 6g make this the final backcheck. The concept and second-review allowances in "
         f"6e(4) address earlier stages. Start the pre-advertisement backcheck {p.pre} calendar days before advertising "
         f"under 6g. For changes to an already advertised solicitation, budget the {p.post} calendar days of comment "
         "backchecking in 6e(4). The thirty-day lead cannot be restarted after publication. Require actual resolution "
         "before opening under 6g and elevate any impasse under 6h."]
    for b,alternatives in selection:
        g=b.group
        lines.append('## '+g.name+' | '+g.src['PACKAGE_TITLE'])
        if g.live:
            lines.append(f'Advertised {g.ad}, opening scheduled {g.bid}. This is a pre-award amendment under FC 18-1. '
                f'Use CO sequence {b.facts["change_number"]} under FC 18-3. '
                'At each revised sheet carry the next numeric mark into the triangle and block. '
                'Each added sheet starts at 1. Put the triangle beside the 0.35 mm cloud. Record the change month, '
                'a common short description and the mark in 3/32 inch lettering. Retain the old sheet IDs. '
                'The number in the continuation identifies the solicitation amendment. FC 18-5.1 takes '
                'precedence over the example in Graphics 7.3. Omit that number on the drawing. '
                'Use the planned release after backcheck as the effective revision date and update it at issue.')
        else:
            lines.append(f"The CO memorandum fixes advertisement on {g.ad}, overriding "
                f"{g.src['ADVERTISEMENT_SCHEDULED']} in the schedule export. Bid opening remains {g.bid}. "
                f"Only {(g.bid-g.ad).days} calendar days separate the two milestones. "
                f"Pre-advertisement incorporation needs the {p.pre}-calendar-day lead in ER 415-1-11 6g. "
                f"Waiting until advertisement instead requires {p.post} calendar days for comment backcheck under 6e(4). "
                "Even with advance production, an amendment cannot issue before advertisement.")
        for mode,trial in alternatives.items():
            state='Advertised amendment' if mode else 'Reissue before advertisement'
            lines.append(f"{state} — {trial.count} feasible choices. Compared {trial.states} distinct decision "
                f"states and checked {trial.layouts} sheet sets. Best costs USD {trial.cost:,.2f}. "
                f"{trial.facts['production_days']} production days, ready {trial.ready}. "
                f"Allow {trial.facts['backcheck_window_days']} calendar days to reach {trial.finish}, against "
                f"{trial.deadline}. Move the {'bid opening' if mode else 'advertisement'} by {trial.facts['delay_days']} days.")
        lines.append(f"Choose {b.facts['issue_state']}. "+('Release as an amendment after approvals.' if b.amend else
                "Incorporate in the base documents with no new mark, revision row, change number or continuation. "
                "Keep legacy history intact.")+
                f" The estimate includes {len(b.sheets)} sheets, {len(b.files)} delivered files and {b.marks:.3f} in² of "
                f"incorporated markup at USD {p.area:g}/in². Measure the interior extents after border insets. "
                "For polygons check the vertex envelope. Apply the PDF scale before the conversion at 72 points/in.")
        if b.overflow:
            paid=[k for k in b.overflow if len(g.sheets[k].blocks)>=3]
            lines.append(f"A/E/C Graphics Standard Release 2.2, 7.3, provides {p.height} rows from bottom to top. "
                f"{len(b.overflow)} blocks are full ({', '.join(b.overflow)}). Figure 7-3 option 1, replace the oldest "
                f"and retain it off plot, costs {len(b.overflow)} × {p.replace:g} = USD {b.opts[1]:,.2f}. "
                f"Figure 7-4 option 2 continues above row {p.height}. Relayout is charged on {len(paid)} congested "
                f"sheets ({', '.join(paid) or 'none'}) with three or more blocks at USD {p.spill:g} each, "
                f"USD {b.opts[2]:,.2f} overall. Apply option {b.option} set-wide to {g.name}, including one common "
                f"convention on sheets with room. Reject option {3-b.option} because it costs "
                f"USD {abs(b.opts[1]-b.opts[2]):,.2f} more. Protect clear plot space on each affected sheet.")
        from signature_room import reserve
        room=reserve(b.files,p.cap)
        safe_mb=math.floor(1000*room)/1000
        lines.append(f'At the minimum file count, maximize the smallest remaining MB per sheet. '
            f'If every sheet grows by at most {safe_mb:.3f} MB during signing, each file still fits. '
            'This rounds the uniform allowance downward. Charge any container overhead against the '
            'same allowance and verify the actual signed sizes. A different file count changes the '
            'processing time, so reprice the schedule if repacking becomes necessary.')
        lines.extend(path_table(b))
        lines.extend(alternatives_table(p,b))
        lines.append('### Check before release')
        for d in b.facts['title_block_defects']:
            s=g.all[d['sheet']]
            why=(f'Seal reads {s.seal}. Reassign to the registered designer of the indicated discipline.'
                 if 'SEAL' in d['defect'] else f'DES {s.des}, DRW {s.drw}, CHK {s.chk}. Obtain an independent check.')
            lines.append('- '+s.no+' — '+why)
        for i,grp in enumerate(b.files,1):
            lines.append(f'- PDF {i} • {sum(x.size for x in grp):.2f} MB • '+', '.join(x.no for x in grp))
    lines.extend(printqueue.summary(p,selection))
    if review:lines+=['## Review priority',review]
    lines.append('Combined estimate at the issued rates — USD '+format(sum(b.cost for b,_ in selection),',.2f')+'.')
    return '\n\n'.join(lines)+'\n'


def packet(p,selection,review='',reasons=None):
    comments,entries,changes,plans=[],[],[],[]
    for b,_ in selection:
        comments.extend(register_comments(p,b,reasons or {}))
        for table,rows in zip((entries,changes,plans),plan(p,b)):table.extend(rows)
    files={'disposition_register.csv':comments,'sheet_index.csv':entries,'revision_log.csv':changes,
           'issue_plan.csv':plans,'continuation_sheet.md':'\n'.join(continuation(p,b) for b,_ in selection),
           'constraint_register.xlsx':register(p,selection),'design_basis.md':basis(p,selection,review)}
    for k,data in files.items():
        if isinstance(data,list):
            cols=json.loads(p.rec.raw(re.escape(k[:-4])+r'\.schema\.json$').decode('utf-8-sig'))['columns']
            if list(data[0])!=cols:raise ValueError('column contract '+k)
    return bundle(files)


def check_prose(narratives,sources,limit=16):
    """Conservative overlap screen. Never echo the matching passage."""
    def spans(text):
        words=re.findall(r'[^\W\d_]{2,}',text.casefold())
        for i in range(len(words)-limit+1):yield tuple(words[i:i+limit])
    requested={span for text in narratives for span in spans(text)}
    for doc in sources:
        if any(span in requested for span in spans(doc)):
            raise ValueError('review for extended overlap with a source')


def audit_charges(p,group,listed,bundles,comments,entries,changes):
    """Rebuild each accounting line from the released files, including timing."""
    amend=listed['issue_state']=='AMENDMENT'
    if group.live and not amend:raise ValueError('base issue after advertisement')
    if listed['n_bundles']!=len(bundles):raise ValueError('PDF count')
    reviewed={r['COMMENT_ID'] for r in comments if r['RESPONSE']=='CONCUR'}
    dissent={r['COMMENT_ID'] for r in comments if r['RESPONSE']=='NON_CONCUR'}
    if (reviewed | dissent)!={c.name for c in group.comments if not c.reason} or not dissent.issubset(
            {c.name for c in group.comments if c.optional}):raise ValueError('disposition ineligible')
    net=math.fsum(c.area for c in group.comments if c.name in reviewed)
    days=math.ceil(len(entries)/p.speed)+len(bundles)*p.bdays+len(dissent)*p.ndays
    ready=p.start+timedelta(days=days)
    if amend:ready=max(ready,group.ad)
    window=p.post if amend else p.pre
    issue=ready+timedelta(days=window)
    slip=max(0,(issue-(group.bid if amend else group.ad)).days)
    if (days,window,slip)!=(listed['production_days'],listed['backcheck_window_days'],listed['delay_days']):
        raise ValueError('disagreement on issue clock')
    extra=0
    for r in changes:
        sh=group.all[r['SHEET_NUMBER']]
        if str(listed['overflow_option'])!=r['OVERFLOW_OPTION']:raise ValueError('mixed block policy')
        if bool(r['MARK'])!=amend or r['DATE']!=(issue.strftime('%b %Y').upper() if amend else ''):
            raise ValueError('revision date or mark')
        if amend and len(sh.history)>=p.height:
            if r['OVERFLOW_OPTION']=='1':extra+=p.replace
            elif r['OVERFLOW_OPTION']=='2':extra+=p.spill*(len(sh.blocks)>=3)
            else:raise ValueError('missing block costs')
    costs=dict(bundles_usd=len(bundles)*p.setup,sheets_usd=len(entries)*p.sheet+net*p.area,
               added_sheets_usd=sum(r['ISSUE_ACTION']=='ADD' for r in entries)*p.added,
               revision_marks_usd=sum(bool(r['MARK']) for r in changes)*p.mark,
               overflow_option_usd=extra,non_concurrence_usd=p.dissent*len(dissent),
               delay_usd=p.step*slip+p.quad*slip**2)
    costs['total_usd']=math.fsum(costs.values())
    ledger=listed['ledger']
    if set(ledger)!=set(costs) or any(not math.isclose(ledger[k],v,rel_tol=0,abs_tol=.00501) for k,v in costs.items()):
        raise ValueError('cost replay')


def replay(raw,p):
    payload=reopen(raw)
    if len(payload)!=7 or len(raw)>25_000_000:raise ValueError('invalid issue size')
    basis=payload['design_basis.md'].decode()
    data=re.findall(chr(96)*3+'json(.*?)'+chr(96)*3,basis,re.S)
    if len(data)!=1:raise ValueError('missing plan data')
    signed=json.loads(data[0])
    from review_history import audit_voids
    audit_voids(p.packages,signed['void_markups'])
    doc=documents(p)
    check_prose([basis.replace(data[0],''),payload['continuation_sheet.md'].decode(),
                 *(r['RESOLUTION'] for r in payload['disposition_register.csv'])],
                (p.rec.text('^'+re.escape(doc[k])+'$') for k in ('fc','cad','graphics','bcoes','dr','atr','record','far','f36')))
    book=openpyxl.load_workbook(bounded_package(payload['constraint_register.xlsx']),read_only=True)
    records=list(book['CONSTRAINT REGISTER'].values)[1:]
    if not records or len(records)>400 or any(not r[2] for r in records):raise ValueError('authority check')
    def key(rows):return {row['SHEET_NUMBER'] for row in rows}
    for group in p.packages:
        def rows(base):return [r for r in payload[base+'.csv'] if r['PACKAGE']==group.name]
        comments=rows('disposition_register')
        entries=[r for r in rows('sheet_index') if r['IN_THIS_ISSUE']=='YES']
        changes=rows('revision_log')
        plans=rows('issue_plan')
        listed=signed['packages'][group.name]
        if Counter(r['COMMENT_ID'] for r in comments)!=Counter(c.name for c in group.comments):
            raise ValueError('comment coverage')
        required=issueproof.check_review(group,comments)
        if any(len(r)!=len(required) or key(r)!=required for r in [entries,changes,plans]):
            raise ValueError('inconsistent revision sets')
        issueproof.check_index(group,rows('sheet_index'),required,changes,plans,listed,p.job,p.height)
        bundles,disc={},{}
        from signature_room import quantity
        for r in plans:
            k=r['BUNDLE_FILE']
            prefix=r['DISCIPLINE_DESIGNATOR']
            if disc.setdefault(prefix,k)!=k:raise ValueError('split discipline')
            size,count=bundles.setdefault(k,(0,0))
            size+=quantity(r['PLOT_PDF_MB'])
            count+=1
            if count!=int(r['BUNDLE_SEQ']) or size>quantity(p.cap) or count>p.pages:raise ValueError('PDF capacity')
            bundles[k]=(size,count)
        audit_charges(p,group,listed,bundles,comments,entries,changes)
    return dict(requirements=len(records),sheets=len(payload['issue_plan.csv']),comments=len(payload['disposition_register.csv']),
                cost=sum(v['ledger']['total_usd'] for v in signed['packages'].values()))
