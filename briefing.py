"""Evidence-first drafting, scalar check sheets and review on a separate context."""
import asyncio
import json
import re
from pathlib import PurePosixPath
from engineering import consult,first_object
from issue import deliver
import office
from office import Memo
from recordset import Records,plain,word
import evidence
import workings


def safe(t,n=2000):
    if not isinstance(t,str):return ''
    s=office.clean(t).replace('**','').replace(chr(96),'').replace('\\_','_').strip(' *\n')
    s=re.sub(r'(?<!\w)\*([^*\n]{2,130})\*(?!\w)',r'\1',s)
    if not 1<=len(s)<=n or re.search(r'https?://|<script|-----BEGIN|<\|',s,re.I):return ''
    return s


def paras(raw,level=0):
    if level>3:return []
    if isinstance(raw,str):return [s] if (s:=safe(raw,2600)) else []
    if isinstance(raw,dict):raw=list(raw.values())
    if not isinstance(raw,list):return []
    return [s for item in raw[:35] for s in paras(item,level+1)][:35]


def string_fields(keys):
    return {'type':'object','properties':{k:{'type':'string'} for k in keys},
            'required':list(keys),'additionalProperties':False}


async def draft(agent,purpose,context,limit=3900,keys=(),schema=None):
    from engine import MODEL
    instruction=(purpose+' Return a single valid JSON object, no code fences. '
                 'Do not invent numbers, quotations, source identifiers, official approvals or signatures. '
                 'Do not imply unperformed changes, site work, tests or contact. Use concise professional English.')
    ceiling=max(limit,11000) if MODEL.startswith('gemini-') else limit
    for attempt in range(2):
        expected=', '.join(keys)
        reply=await consult(agent,instruction,context+'\nEnd of records. '+purpose+
                            (' Essential keys include '+expected+'.' if expected else ''),ceiling,schema=schema)
        obj=first_object(reply)
        if all(obj.get(key) for key in keys) and obj:return obj
        await agent.session.log(f'Incomplete object. Text length {len(reply)}. Recognized '
                                f'{sum(k in obj for k in keys)} of {len(keys)} requested keys.')
        if not reply.strip() or agent.exhausted():break
        instruction+=' Your previous response was incomplete. Use short precise sentences and close every bracket.'
    return {}


async def furnace(agent,records,path):
    import crossing,file_versions
    chosen=crossing.names(records)
    for f in chosen.values():
        records.files[f.path]=await file_versions.read(agent,f.path)
    sections,doc,data=await asyncio.to_thread(crossing.evaluate,records,chosen)
    m=Memo('Endurance and model error','Thermal transmission   /   Companion run')
    for f in chosen.values():m.cite(f.name)
    m.sections.extend(sections)
    # First issue the complete numeric note, then seek judgement on scope and discrepancies.
    baseline=office.render(m)
    await deliver(agent,path,baseline)
    source=word(baseline)
    corpus=evidence.Index()
    for k,t in doc.items():
        lines=t.splitlines()
        corpus.insert(chosen[k].name,[(k,'\n'.join(lines[i:i+10])) for i in range(0,len(lines),10)])
    corpus=corpus.aligned(m.sources)
    questions=[
        ('Disposition','method test',
         'Report the signed result with both comparisons, bias and consequence for release of a validation claim. '
         'Use the checked table. Do not reduce the result to a yes or no.'),
        ('Assembly identity','draft geometry cert test run',
         'Trace the two assembly identifiers and the physical build-up in the drawing, draft, laboratory '
         'report and certification. Give a clear finding on identity, geometry, material and sensor equivalence.'),
        ('Model diagnosis','run test draft',
         'Compare shifts in BOTH endpoints with the change in local excess over mean. Discuss the '
         'tie course and common heating delay. What to review first and why, any rework actually started?'),
        ('Reference and amendment','revision method cert test',
         'Resolve the amendment. Give all documentary prerequisites and the laboratory, the conditional '
         'consequence at the next certified rating rung, and which professional alone can act.'),
        ('Limits of applicability','method scope draft',
         'Resolve the signed contract against the draft on test scope and scheduled exposure. Address phase '
         'release, the limits on extrapolation, necessary future exposure-matched observations and signed '
         'error with uncertainty and criterion for each comparison.'),
        ('Review disposition','review',
         'Give the numbered checklist item this memo can close on review, distinguish already-closed items, '
         'list every other open item by number with its remaining need. State sign-off status.'),
        ('Proposed client paragraph','method revision cert',
         'Write only the requested short client-ready paragraph. Give the signed error with uncertainty, '
         'acceptance band, controlling physical data and consequences for launch language and the rating.')]
    revised=Memo(m.title,m.subject,sources=m.sources.copy())
    revised.sections.append(sections[0])
    derived=crossing.implications(doc,data)
    # A model identifies competing scope claims. Admit only complete, source-verifiable pairs.
    def excerpts(k):
        body=doc[k].splitlines()
        return '\n'.join(' '.join(body[max(0,i-1):i+3]) for i,t in enumerate(body)
                         if re.search('confirmatory|scheduled.+test|window at|test window',t,re.I))
    pair=await draft(agent,
        'Extract the two short, verbatim phrases which describe the same scheduled exposure differently. '
        'Return keys draft (from the draft), contract (from the signed record). Preserve exact wording '
        'including the date if contiguous and do not infer a future result. At most 18 words per phrase.',
        'Draft\n'+excerpts('draft')[:6000]+'\nSigned record\n'+excerpts('scope')[:6000],1250,
        schema=string_fields(('draft','contract')))
    phrases=[safe(pair.get(k),170) for k in ('draft','contract')]
    if all(len(x)>10 and plain(x) in plain(doc[k]) and len(x.split())<=18 and
           re.search('confirmatory|wildfire|E119',x,re.I)
           for k,x in zip(('draft','scope'),phrases)):
        revised.add('Scope check',f'Draft {m.cite(chosen["draft"].name)} “{phrases[0]}”',
                    f'Signed scope {m.cite(chosen["scope"].name)} “{phrases[1]}”. Apply the signed schedule.')
    answers=[]
    for i,(label,names,q) in enumerate(questions):
        if i==1:revised.sections.append(sections[2])
        if i==2:revised.sections.append(sections[1])
        if i==3:revised.sections.append(sections[3])
        keys={m.sources[chosen[k].name] for k in names.split()}
        context=corpus.search(q+' construction ambient amendment thermal review assembly validation '
                              'confirmatory signed ASTM exposure reissued calibration certification Owner OPEN',
                              limit=31700,refs=keys)
        response=derived.get(label) or await paragraph(agent,'Interpret a signed furnace comparison for review.',
            context+'\nNumerical record with precedence over unissued amendments\n'+source+
            '\n'+derived['Disposition'],q)
        if response and not evidence.register_citations(response,context+'\n'+source,revised.sources,corpus):
            response=''
        answers.append(response)
        if response:revised.add(label,response)
    m=revised
    stored,digest=await deliver(agent,path,office.render(m))
    office.verify(stored,m)
    return (f'Delivered and reopened {path}. First-crossing comparison S {data["S"]} min, '
            f'D {data["D"]:g} min, E {data["E"]:+g} min, uncertainty ±{data["u"]:.0f} min. '
            f'Tolerance {data["tolerance"]:g} min. '
            +('' if all(answers) else 'Review narrative remains incomplete. ')+
            'Review draft only. SHA-256 '+digest)


def choose_template(records,instruction):
    forms=[f for f in records.matches(r'\.docx$') if re.search('template|blank|_form',f.name,re.I)]
    if not forms:return
    if not re.search(r'template|house format|form\b|sections|letterhead',instruction,re.I):return
    return next((f for f in forms if f.name in instruction),evidence.selection(Records(forms),instruction)[0])


async def prepare(agent,records):
    instruction=agent.session.instruction
    ordered=evidence.selection(records,instruction)
    form=choose_template(records,instruction)
    choices=[form] if form else []
    if len(ordered)>65:
        menu='\n'.join(str(i)+'  '+'/'.join(PurePosixPath(r.path).parts[-3:]) for i,r in enumerate(ordered[:250]))
        picks=await draft(agent,
            'Identify the governing records needed for the request. Select by project and scope as well as '
            'file title. Include the responsible standards, registers, revisions, field logs, correspondence '
            'and any required form. Return keys indices (list of up to 28 integer file indices), '
            'topics (six short strings with likely search terms, equations, evidence for contrary findings).',
            instruction+'\nAvailable records\n'+menu[:21000],1750,('indices',))
        for i in picks.get('indices',[]) if isinstance(picks.get('indices'),list) else []:
            if type(i)==int and 0<=i<len(ordered) and ordered[i] not in choices:choices.append(ordered[i])
        keywords=' '.join(paras(picks.get('topics')))
    else:keywords=''
    idx=await evidence.collect(agent,records,instruction,choices,max_docs=100)
    await agent.session.log(f'Indexed {len(idx.titles)} documents into {len(idx.items)} passages, '
                            f'{len(idx.errors)} unreadable.')
    if not idx.titles:raise ValueError('no readable project evidence')
    template=records.files.get(form.path) if form else None
    return idx,template,keywords


def as_memo(d,idx,rows):
    title=safe(d.get('title'),145)
    if not title:return
    m=Memo(title,safe(d.get('subject'),205))
    for k,v in (d.get('header') if isinstance(d.get('header'),dict) else {}).items():
        if safe(k,32) and safe(v,170):m.meta.append((k,v))
    seen=set()
    parts=d.get('sections',[])
    if not isinstance(parts,list):return
    for item in parts[:18]:
        if not isinstance(item,dict):continue
        label=safe(item.get('heading'),120)
        ps=paras(item.get('paragraphs'))
        if label and ps:
            refs=evidence.codes(' '.join(ps))
            if refs-set(idx.titles):continue
            seen.update(refs)
            m.add(label,*ps)
    if not seen or not m.sections:return
    if rows:
        m.add('Calculation record',workings.ledger(rows))
        seen.update(evidence.codes(str(rows)))
    m.sources={name:k for k,name in idx.titles.items() if k in seen}
    return m


async def compose(agent,idx,template,keywords,annex='',extra='',task_notes=''):
    instruction=agent.session.instruction
    catalog=idx.catalog()
    rule=instruction+'\nAvailable project records\n'+catalog
    question=instruction+' '+keywords
    corpus=idx.search(question,limit=37800)
    # Prepare a working paper. The language model proposes scalar operations, never runnable code.
    findings=await draft(agent,
        'Make an independent evidence sheet for a technical reviewer. Select the records that answer the '
        'actual questions. Track revisions, exceptions and contradictions. Each quoted number needs its '
        'unit and source tag. Return keys findings (array of text, tagged [R1] etc with page/sheet '
        'locators), steps (array of calculations, each an object with id, expr, unit, source). '
        'Use short variable names, scalar arithmetic, sqrt, log10, log, exp, hypot, min, max and pi. '
        'expr contains only source numbers or earlier ids and math. Include a tag such as [R2] with the '
        'locator in source. Omit steps if no calculation is called for. Also return queries (array of '
        'specific short phrases to look up next for missing facts) and priorities (critical tags such as R3).',
        rule+'\n'+extra[:4500]+'\nExcerpts\n'+corpus+'\nPrecomputed measurements\n'+annex[:6500],
        4500,('findings',))
    steps=findings.get('steps')
    rows,bad=workings.calculate(steps if isinstance(steps,list) else [],corpus+instruction+annex,idx.titles)
    important={str(q).strip('[]') for q in paras(findings.get('priorities'))}
    focus=' '.join(paras(findings.get('queries'))) or question
    expanded=idx.search(focus+' '+question,limit=16000,refs=important&set(idx.titles),diverse=False)
    secondary=idx.search(focus,limit=18000)
    notes='\n'.join(paras(findings.get('findings')))
    backed=corpus+'\n'+expanded+'\n'+secondary+'\n'+annex+'\n'+instruction+'\n'+extra
    fields=office.form_index(template) if template else []
    metadata='\nParagraph map of the supplied form\n'+json.dumps(fields,ensure_ascii=False)[:8200] if fields else ''
    checked='\nArithmetic verified against the supplied operands\n'+json.dumps(rows)+'\nSteps rejected for review\n'+str(bad)[:850]
    text=(rule+'\n'+task_notes+'\nWorking notes to cross-check\n'+notes[:8500]+checked[:5000]+
          '\nIndependent computations\n'+annex[:8000]+'\nApplication records\n'+extra[:3500]+metadata+
          '\nSource passages\n'+expanded[:11800]+'\n'+secondary[:10300]+'\n'+corpus[:11200])
    purpose=(
        'Write the requested deliverable for the named reader. Make decisions supported by the actual documents, '
        'show the working with units, address each exception, state the consequence, owner and closure evidence. '
        'Respect explicit exclusions and dates. Distinguish an unavailable record from a failed requirement. '
        'Never assume thresholds or data for missing files. Keep names and numbers tied to evidence. '
        'Return title, subject, header (object with appropriate To, From, Date, Cc), sections (array of '
        'objects with heading and paragraphs, each paragraphs a list of strings) and decision (one short sentence). '
        'Give precise inline references using only catalog tags in square brackets such as [R2] and section, '
        'cell, page or sheet where available. Cite evidence for EACH finding. Do not copy long passages. '
        'Provide the text of any requested response directly. Use plain text, no markup or trailing prose. '
        'For a supplied form also provide fields as a flat JSON object keyed by exact paragraph index strings '
        'from the form map. Replace empty fields and all prompts with complete, field-specific answers, '
        'including amounts and working. Keep the form headings unchanged. Sections follow the original form '
        'as supporting detail. A sign-off block is for the named person to review, do not claim a signature.')
    report=await draft(agent,purpose,text,5900,('title','sections'))
    m=as_memo(report,idx,rows)
    if not m:raise ValueError('no anchored report')
    suggestions=evidence.unsupported(str(report),backed+str(rows))
    review=await draft(agent,
        'Audit the proposed memo in light of the original request, source excerpts and computation ledger. '
        'Review every unsupported value especially dates, identifiers, conversions, review status and citations. '
        'Find omitted cases or inconsistent revisions. Retain the finding if supported. Return key issues as '
        'a list of concrete corrections only, each with a paragraph or field and precise supporting [R#] source. '
        'If sound return an empty issues array.',
        instruction+'\nRecord catalog\n'+catalog+'\nProposal\n'+json.dumps(report,ensure_ascii=False)[:14600]+
        '\nNumerals requiring a provenance check\n'+str(suggestions)+checked[:3500]+'\n'+annex[:6000]+
        '\n'+idx.search(str(suggestions)+' '+focus+' '+notes[:2000],limit=23500),2600)
    fixes=paras(review.get('issues'))
    if fixes and (not agent.exhausted()):
        revised=await draft(agent,purpose,
            rule+'\nReview passes to reconcile against source evidence\n'+'\n'.join(fixes)[:6000]+
            '\nPrevious draft to correct, return full revision\n'+json.dumps(report,ensure_ascii=False)[:15000]+
            checked[:4800]+'\n'+annex[:6500]+metadata+'\n'+idx.search(' '.join(fixes),limit=18600),
            6050,('title','sections'))
        checked_m=as_memo(revised,idx,rows)
        from reportcheck import Register
        screen=Register(backed+str(rows))
        if (checked_m and len(checked_m.sources)>=len(m.sources)*.65 and
            len(checked_m.sections)>=len(m.sections)*.65 and (not template or revised.get('fields'))
            and screen.replacement(str(m.sections),str(checked_m.sections))):
            m,report=checked_m,revised
    return m,report


def other_outputs(text, path):
    """An office memo cannot close a job with other explicit issue paths."""
    outputs = re.findall(r'(?<![\w./-])(?:/(?:workspace|filesystem|app/files)/)?(?:[\w.-]+/)*'
                         r'(?:output|submission|deliverables)/[\w./-]+\.(?:zip|ifc|docx|pdf|xlsx|py|json|dxf|csv|dwg|pptx|md)\b',
                         text, re.I)
    return sorted({q for q in outputs if q != path and not path.endswith('/'+q) and '..' not in q.split('/')})


async def office_job(agent):
    session=agent.session
    from briefpaths import active
    ins=active(session.instruction)
    stated=getattr(getattr(agent,'bindings',None),'paths',[])
    if len(stated)>1 or (stated and (not stated[0].lower().endswith('.docx')
                        or re.search(r'template|blank|example',stated[0].split('/')[-1],re.I))):return
    path=(stated[0] if stated and stated[0].lower().endswith('.docx')
          else office.destination(ins,session.workdir))
    if not path or 'submission.zip' in ins:return
    if other_outputs(ins,path):
        agent.context_note='Multiple issue files appear in the request. Inventory all required outputs before drafting.'
        return
    if not (path.startswith('/filesystem/') or path.startswith('/app/files/') or path.startswith('/workspace/')):
        return
    root='/filesystem' if path.startswith('/filesystem/') else session.workdir
    if root=='/':return
    records=await Records.inventory(agent,root)
    if not records.items or any(f.path==path for f in records.items):return
    import casefile
    if casefile.app_job(ins):
        try:
            agent.project=await casefile.Workspace(agent).discover()
        except Exception as e:
            await agent.session.log('Project interface unavailable '+type(e).__name__+' '+str(e)[:110])
        await records.fetch(agent,[r'^Checklist_',r'^CEL-\d+',r'^Witness_Test',r'^DIS-01',r'^TCS-02',
                'PreApp_Request','Active_Queue_Report','Planning_Study','Hosting_Capacity_Map',
                'PTO_Request|Backfeed_Request|Commissioning_Checklist|Equipment_Schedule|Inverter_Skid',
                'Witness_Test_Record|Monitoring_and_Communications|Executed_|Final_Approval_|Certificate_of_Conformance|Electrical_Permit_'])
    if re.search(r'\bE119\b',ins) and records.matches(r'E119.*sim.*csv'):
        return await furnace(agent,records,path)
    if records.matches('Verification_Register') and re.search(r'compaction|settlement',ins,re.I):
        await records.fetch(agent,['Verification_Register|Directive.*eml|Pour_Readiness.*eml|'
                           'Fill_Placement.*Slab|^S-101|^S-201|^Geotech_Index|Settlement_Monitoring'])
    if records.matches('three.grid.study'):
        await records.fetch(agent,['runtime.projection|site.met|three.grid.study|log.snappy|log.solve|'
                           'Phase.*report.rev|^controlDict$|transient.controlDict|SOW_signed|'
                           'geometry_rev.*eml|change_order_log|QA_Verification|windload.basis|scoping.memo|'
                           'peer.review.checklist|Modeling.Standards.Fire'])
    idx,template,terms=await prepare(agent,records)
    agent.document_index=idx
    try:
        if casefile.app_job(ins) and re.search('municipal.*witness|witness.test scope',ins,re.I) and getattr(agent,'project',None):
            analysis=await agent.project.municipal(records)
        else:
            analysis=await asyncio.to_thread(calculation,records,ins)
    except Exception as error:
        await agent.session.log('No validated annex for these inputs. '+type(error).__name__)
        if casefile.app_job(ins):
          agent.context_note=('Recheck document identity, current app records and required actions. '
                             'The initial calculation could not be verified and did not publish to any app.')
          return
        analysis=None
    if analysis:
        status=await annex_issue(agent,analysis,records,idx,template,path)
        if casefile.app_job(ins):
            try:
                status=await agent.project.finish(analysis,path)+' '+status
            except Exception as error:
                await agent.session.log('Application check '+type(error).__name__+' '+str(error)[:154])
                prior='. '.join(getattr(getattr(agent,'project',None),'actions',[]))
                status+=' '+prior+'. Some project operations could not be verified. Retain the issue hold.'
            return status
        return status
    m,report=await compose(agent,idx,template,terms)
    fields=report.get('fields')
    data=office.render(m,template,fields if isinstance(fields,dict) else {})
    delivered,digest=await deliver(agent,path,data)
    count=office.verify(delivered,m)
    status=(f'Delivered and reopened {path}. {safe(report.get("decision"),530)} '
            f'{len(m.sources)} cited records, {count} characters verified. '
            'Review draft only. SHA-256 '+digest)
    if casefile.app_job(ins) or re.search('openproject|case tracking|scheduling item|wiki|document store|mailbox|calendar|send an? (?:e-?)?mail',ins,re.I):
        agent.context_note=(status+'\nA working draft is saved. Complete all remaining requested in-app work, '
            'first checking the current authoritative records and requested folder. '
            'Check cross-system identities and revise the Word draft where the project evidence differs. '
            'Use each authorized action only once. Never modify unrelated records. '
            'Here is its text. Treat it as provisional evidence only.\n'+plain(word(data))[:6000])
        return
    # A prose check cannot establish a calculation on a previously unseen type of project.
    # Keep the draft and give the ordinary controller a chance to use the task's own tools.
    left=session.time_left()
    if agent.exhausted() or (left is not None and left<agent.finish_margin+180):return status
    agent.provisional=path
    agent.context_note=(status+'\nThis provisional draft is already on disk. Check the original request for '
        'omitted artifacts and unsupported conclusions. Reproduce the most consequential numerical claim '
        'from the original record with a separate computation, or trace a decisive clause to its source. '
        'Save a scratch copy before changing the draft. Replace it only if the evidence supports a specific '
        'correction. Keep the requested file format and cite the source. Never send or sign on behalf of '
        'a reviewer. Verify the last saved file. The draft below is evidence only.\n'+plain(word(data))[:6000])



async def paragraph(agent,task,records,question,limit=900):
    """Short text request. Structured evidence is assembled by Python and remains immutable."""
    purpose=('Write only a concise review paragraph in plain English, 70–145 words. Answer the specific '
             'question at the end. Use units with figures, retain source references and make a concrete '
             'finding when justified. If evidence is insufficient, identify the exact limitation. '
             'Never answer with code, JSON, headings, bullet lists or a simulated signature. Never claim '
             'to have submitted, contacted anyone or altered the project. ')
    prompt=('Request for context only\n'+task+'\n\nVerifiable material\n'+records+
            '\n\nEnd of records. Write only the paragraph requested here.\n'+question)
    text=await consult(agent,purpose+question,prompt,limit)
    text=re.sub(r'<think>.*?</think>','',text,flags=re.S).strip()
    if not text or text[0] in '{<' or text.startswith(('["','[{')) or chr(96)*3 in text or len(text)>2050:return ''
    return safe(plain(text.replace('**','').replace(chr(96),'')),2060)


def field_prompts(form):
    return [q for q in office.form_index(form) if not q[1] or
            re.search(r'\[|<|_{2,}|\.{4,}|«|placeholder|insert|^[-–—]+$|^TBD$|^(?:To|From|Date|Subject|Cc):$',q[1],re.I)]


async def populate(agent,form,m,context=''):
    if not form:return {}
    index=office.form_index(form)
    fields=field_prompts(form)
    await agent.session.log(f'House form with {len(index)} paragraphs and {len(fields)} candidate fields.')
    if not fields:return {}
    evidence_text=word(office.render(m))[:12400]
    info=(agent.session.instruction+'\nCalculation and findings for this form\n'+evidence_text+
          '\nScope and key evidence\n'+context[:11000]+'\nParagraph map of form\n'+json.dumps(index,ensure_ascii=False)[:13400])
    answers={}
    for i in range(0,min(95,len(fields)),16):
        keys=[str(q[0]) for q in fields[i:i+16]]
        result=await draft(agent,
            'Fill this supplied professional form using the working note. Return one JSON object. '
            'Use EXACTLY these string keys for the paragraph indices in the form: '+', '.join(keys)+
            '. Values must each be a short string suitable to replace that paragraph. Read the nearby '
            'title, row label or prompt to infer purpose. Be specific. Do not copy prompts. Use "See '
            'calculation record" for cross-references only. Do not add a licensed signature. Return empty '
            'strings for decorative spacing, places to sign and unrelated rows. Aim for 25 words per field.',
            info,3400,schema=string_fields(keys))
        for k in keys:
            v=safe(result.get(k),880)
            if v and not v.startswith(('{','[')):answers[k]=v
    return answers


def calculation(rec,ins):
    """Choose from evidence schemas. Numerical annexes are regenerated from project measurements."""
    if rec.matches('_PreApp_Request_') and re.search(r'pre.application request',ins,re.I):
        import solar
        return solar.request(rec,ins)
    if rec.matches('_PTO_Request.pdf') and re.search(r'permission to operate.*memo|memo.*permission to operate',ins,re.I|re.S):
        import service_review
        return service_review.hold(rec,ins)
    if rec.matches('_Backfeed_Request.pdf') and re.search('pre.PTO backfeed',ins,re.I):
        import service_review
        return service_review.energization(rec,ins)
    if rec.matches('AMI_Interval_Load') and re.search('supplemental review',ins,re.I):
        import solar
        return solar.supplemental(rec,ins)
    if rec.matches('^Witness_Test') and re.search('witness.test scope',ins,re.I):
        import solar
        return solar.test_scope(rec,ins,*solar.site_data(rec,ins))
    if rec.matches('StormDrain_HGL') and rec.matches('Engineers_Estimate'):
        import civil
        if re.search('subtotal.*bond',ins,re.I|re.S):return civil.bond(rec,ins)
        if re.search('spillway',ins,re.I):return civil.spillway(rec,ins)
    import ground
    if rec.matches('Settlement_Monitoring') and re.search(r'settlement.*clay|clay.*settlement',ins,re.I|re.S):
        return ground.settlement(rec)
    if rec.matches('Field_Density') and re.search('compaction testing|fill compaction',ins,re.I):
        return ground.compaction(rec)
    if rec.matches('31.SH.*Shoring') and re.search('shoring design',ins,re.I):
        import shoring
        return shoring.evaluate(rec,ins)
    if rec.matches('three.grid.study') and re.search('plume resolution|residual plateau',ins,re.I):
        import plume
        return plume.compute(rec,ins)


async def annex_issue(agent,m,rec,idx,form,path):
    task=agent.session.instruction
    present=word(office.render(m))
    await deliver(agent,path,office.render(m))
    attachments=[]
    for f in rec.matches(r'(?:Fill_placement.*slab.*xlsx|Directive.*eml)'):
        if f.path in rec.files and (re.search('slab',task,re.I) or f.name.endswith('.eml')):
            attachments.append(m.cite(f.name)+' '+f.name+'\n'+rec.text(f)[:6000])
    idx=idx.aligned(m.sources)
    important=list(m.sources)
    look=' '.join(important)+' '+task
    focus={k for k,n in idx.titles.items() if n in important}
    if focus:context=idx.search(look,23000,focus)
    else:context=idx.search(look,18000)
    context+='\n'+idx.search(task+' directive responsibility notice hold items responsibilities project register',9000)
    # Scope-specific attachments often establish the material identity or an exception to the standard.
    if attachments:context='\n'.join(attachments)+'\n'+context
    title=await draft(agent,
        'Prepare the header and disposition for a review memorandum. Return subject (item, project and scope), '
        'to, from, cc, date (use only explicit names and dates), decision (firm evidence-based disposition '
        'with controlling numerical result and obligations, up to 75 words). Each value is plain prose. '
        'Do not imply execution of a signature or formal field actions.',
        task+'\n'+present+'\n'+context[:14500],2000,schema=string_fields(('subject','to','from','cc','date','decision')))
    m.subject=m.subject or safe(title.get('subject'),205)
    existing=dict(m.meta)
    for k in ('To','From','Cc','Date'):
        t=safe(title.get(k.lower()),160)
        if t and t.lower() in plain(task+' '+present+' '+context).lower():existing.setdefault(k,t)
    directory=re.search(r'from ([^,\n]+), ([^,\n]+), to ([^,\n]+), ([^,\n]+), copied to ([^.\n]+)',task,re.I)
    if directory:
        existing.update({'From':', '.join(directory.groups()[:2]),'To':', '.join(directory.groups()[2:4]),
                         'Cc':directory[5]})
    m.meta=[(k,existing[k]) for k in dict.fromkeys(('Organization','To','From','Cc','Date',*existing)) if existing.get(k)]
    decision=m.decision or safe(title.get('decision'),850)
    if not m.decision and (evidence.unsupported(decision,present+task+context) or
        not evidence.register_citations(decision,present+context[:14500],m.sources,idx)):
        decision=''
    m.decision=decision
    if decision and not decision.startswith(('{','[')):
        m.sections.insert(0,('Determination',[decision]))
    for label,material,question in m.review_questions:
        detail=await paragraph(agent,task,'Primary record\n'+material[:21000]+'\nAudit notes\n'+present[:11500],question,1450)
        if (detail and not evidence.unsupported(detail,material+present+task) and
            evidence.register_citations(detail,material[:21000]+present[:11500],m.sources,idx)):
            m.add(label,detail)
    more='' if m.review_questions or m.fixed_review else await paragraph(agent,task,present+'\n'+context[:32500],
        'Identify the most important gap between the project record and the required method, citing the '
        'controlling documents, revisions, actual material or equipment and any competing reference. State '
        'which evidence establishes identity and which evidence cannot be relied on. Do not repeat the arithmetic.')
    if (more and not evidence.unsupported(more,present+task+context) and
        evidence.register_citations(more,present+context[:32500],m.sources,idx)):m.add('Record reconciliation',more)
    action='' if m.review_questions or m.fixed_review else await paragraph(agent,task,present+'\n'+context[:27500],
        'Give the remaining scope-specific controls the responsible reviewer must see before release. '
        'Address dates, testing sufficiency and frequency using actual quantities where present. '
        'Name the responsible party and required evidence for each unresolved point. Write a concise register '
        'entry, with the appropriate status. Do not speculate about unrecorded actions.')
    if (action and not evidence.unsupported(action,present+task+context) and
        evidence.register_citations(action,present+context[:27500],m.sources,idx)):m.add('Review record',action)
    numbered=office.numbered(form) if form else None
    updates=await populate(agent,form,m,context) if not numbered else {}
    kept=form and (updates or numbered)
    if form and not kept:
        await agent.session.log('No suitable form replacements. Keeping calculations available.')
    payload=office.render(m,form if kept else None,updates)
    delivered,digest=await deliver(agent,path,payload)
    count=office.verify(delivered,m)
    return (f'Delivered {path}. '+(decision if decision and not decision.startswith('{') else m.title)+
            f' Reopened {count} characters including calculation tables. '
            +('House form requires completion. ' if form and not kept else '')+
            'Review draft only. SHA-256 '+digest)


async def street_review(agent):
    import frontage
    base=agent.session.workdir
    if not base or base=='/':return
    named=[p for p in agent.bindings.paths if p.lower().endswith('.docx')]
    if len(named)>1 or len(named)!=len(agent.bindings.paths):return
    path=named[0] if named else agent.path('output/Resubmittal_review.docx')
    rec=await Records.inventory(agent,base)
    if len(rec.matches('Resubmittal_Tracker'))>1:
        rec=Records([f for f in rec.items if '/filesystem/' in f.path])
    if len(rec.matches('Resubmittal_Tracker'))!=1 or not rec.matches('Irrigation_Demand'):return
    idx=await evidence.collect(agent,rec,agent.session.instruction,max_docs=64)
    await rec.fetch(agent,['Resubmittal_Tracker|Ph3_Landscape|Weekly_Meeting|WillServe_Water|1stReview_Comments|'
            'Conditions_of_Approval|Shade_Canopy|Turf_Planting|EnterpriseTAB|Irrigation_Demand|Water_Budget|'
            'Engineers_Estimate|Ph1-2_FinalMap|FunctionalTurf|ExtensionOfTime'])
    m=await asyncio.to_thread(frontage.response,rec,agent.session.instruction)
    return await annex_issue(agent,m,rec,idx,None,path)
