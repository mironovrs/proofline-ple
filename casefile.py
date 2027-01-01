"""Discover document and case interfaces provided by a simulated project."""
import re
import json
import base64
import posixpath
import app_receipt
from recordset import plain
from datetime import datetime


class Workspace:
    def __init__(self,agent):
        self.agent=agent
        self.names={}
        self.request=agent.session.instruction

    async def discover(self):
        await self.agent.connect_mcp()
        for name,(_,item) in self.agent.mcp.items():
            raw=item['name']
            if raw in self.names:raise ValueError('ambiguous project tool')
            self.names[raw]=name
        self.jobs=[]
        self.pages=[]
        self.actions=[]
        self.project=None
        if 'openproject_mcp_list_projects' not in self.names:return self
        projects=await self.rows('openproject_mcp_list_projects','projects')
        backlog=[x for x in projects if x.get('active') and re.fullmatch('DER Program Backlog Review',x['name'],re.I)]
        if len(backlog)!=1:return self
        self.project=backlog[0]['id']
        await self.refresh()
        if 'wiki_js_mcp_list_pages' in self.names and 'wiki' in self.request.lower():
            self.pages=await self.rows('wiki_js_mcp_list_pages','pages',limit=100)
        return self

    async def request_app(self,name,**params):
        result=await self.call(name,{'request':params})
        if not isinstance(result,dict) or result.get('success') is False:raise ValueError('invalid response '+name)
        return result

    async def rows(self,name,field,**params):
        result=await self.request_app(name,**params)
        return result[field]

    async def refresh(self):
        data=await self.request_app('openproject_mcp_list_work_packages',project_id=self.project,page_size=100)
        if not app_receipt.complete(data,data.get('work_packages'),100):
            raise ValueError('incomplete work package listing')
        self.jobs=[r for r in data['work_packages'] if r.get('project_id')==self.project]

    async def page(self,record):
        r=await self.request_app('wiki_js_mcp_get_page',id=record['id'])
        return r.get('page') or r

    async def call(self,name,params):
        server,t=self.agent.mcp[self.names[name]]
        if not app_receipt.reserve(self.agent,self.names[name],t['name'],params):
            raise ValueError('duplicate project action')
        ans=await server.call(t['name'],params)
        if ans.startswith('error:'):raise ValueError('app rejected '+name)
        try:
            return json.loads(ans)
        except json.JSONDecodeError:
            return ans


    def assignment(self,pattern):
        options=[q for q in self.jobs if re.search(pattern,q['subject'],re.I)]
        if len(options)!=1:raise ValueError('ambiguous case match')
        return options[0]

    async def details(self,pk):
        r=await self.request_app('openproject_mcp_get_work_package',work_package_id=pk)
        q=r.get('work_package') or r
        if q.get('id')!=pk or q.get('project_id')!=self.project:raise ValueError('project mismatch')
        return q

    async def municipal(self,rec):
        import solar
        ins=self.request
        case=self.assignment(r'municipal.*(?:witness|waiver)')
        case=await self.details(case['id'])
        description=plain(case.get('description'))
        cutoff=solar.cutoff(ins)
        sites,current,old=solar.site_data(rec,ins)
        citations=[]
        self.unresolved=[]
        for q in sites:
            phrase=re.escape(q.name.split()[0])
            closed=re.search(phrase+r'.{0,55}?(?:withdrew|withdrawn|removed).{0,42}?(\d\d/\d\d/\d{4})',description,re.I)
            if closed and datetime.strptime(closed[1],'%m/%d/%Y')<=cutoff:
                q.scope=False
                q.note=f'Withdrawal {closed[1]} precedes this cut-off. Remove from coverage, scheduling and release.'
                q.source='OpenProject #'+str(case['id'])
                continue
            matches=[t for t in self.pages if 'checklist' in t['title'].lower() and re.search(phrase,t['title'],re.I)]
            if len(matches)!=1:
                self.unresolved.append(q.name)
                continue
            page=await self.page(matches[0])
            wiki=plain(page.get('content') or '')
            q.source=f'Commissioning wiki, {matches[0]["title"]} (page {matches[0]["id"]})'
            citations.append(q.source)
            # A later installation note takes precedence over cover data.
            mismatches=[m[0] for m in re.finditer(r'.{0,55}(?:field note|substitut|swap|as.install|replac|correcti|actual|verified on site|redline|final invoice|nameplate photo|postscript|addendum|reconcil).{1,185}',wiki,re.I)]
            names={key:row[2] for edition in [*old,current] for key,row in edition.rows.items()}
            changes=[]
            for sample in mismatches:
                for code in re.findall(r'\b[A-Z]{2,6}-\d{2,4}[A-Z0-9-]*\b',sample):
                    if code==q.code or code in q.text or code.startswith(('PXA-','CEL-','ALN-','AFE-','ENG-')):continue
                    maker=names.get(code)
                    if not maker:
                        makers=[x for x in names.values() if x and x in sample[:sample.index(code)]]
                        maker=makers[-1] if makers else ''
                    if maker and re.search(r'(?:installed|substitut|replace|swap|actual)',sample,re.I):
                        changes.append((code,maker))
            if len(set(changes))==1:
                code,maker=changes[0]
                q.note=f'Use the field revision {maker} {code} over the {q.cover} submission cover. Confirm revised checklist and protective equipment before release.'
                q.code=code
                q.cover=maker+' '+code
            elif changes or not wiki or q.code not in wiki:
                q.note='Hold for installed-model reconciliation. The submission and commissioning records need a field check.'
                self.unresolved.append(q.name)
            else:
                q.note=f'Checked {q.code} against both checklist and commissioning record. '
                if not solar.listed(q,current):
                    q.note+='Override any waiver pre-mark. Carry the actual installed unit to witnessed testing.'
                else:q.note+='The listing permits a referral. It does not record an approved waiver.'
        m=solar.test_scope(rec,ins,sites,current,old,
            f'OpenProject #{case["id"]} ({case["subject"]}) controls membership. '
            'Use the commissioning wiki records for field changes and the dated equipment-list body for carriage.')
        for title in citations:m.cite(title)
        m.cite(f'Case #{case["id"]} • '+case['subject'])
        m.batch=sites
        m.unlisted=[q for q in sites if q.scope and not solar.listed(q,current)]
        m.case=case
        m.queue_note=(m.decision+' '+' '.join(q.name+': '+('withdrawn' if not q.scope else q.cover+
                    (' — witness test required' if q in m.unlisted else ' — carried, refer to Standards'))+'.' for q in sites)+
                   ' No waiver issued. Retain all PTO holds until the signed disposition and live telemetry are on file.')
        return m

    async def add_task(self,subject,note):
        def match():
            return [q for q in self.jobs if plain(q['subject']).casefold()==plain(subject).casefold()]
        async def current():
            await self.refresh()
            found=match()
            if len(found)!=1:raise ValueError('missing or duplicate scheduling item')
            return await self.details(found[0]['id'])
        def agrees(item,reply):
            acknowledged=(reply or {}).get('work_package') or {}
            return (plain(item.get('subject'))==plain(subject)
                    and plain(item.get('description'))==plain(note)
                    and str(item.get('status','')).casefold() not in {'closed','rejected','cancelled'}
                    and not item.get('is_closed')
                    and (not isinstance(acknowledged,dict) or acknowledged.get('id',item['id'])==item['id']))
        await self.refresh()
        if match():
            obj=await current()
            if not agrees(obj,None):raise ValueError('prior scheduling item differs')
        else:
            push=lambda:self.request_app('openproject_mcp_create_work_package',project_id=self.project,
                                         subject=subject,description=note)
            obj,lost=await app_receipt.observe_once(push,current,agrees)
            if lost:self.actions.append('Recovered a missing acknowledgement by reading the saved item')
        self.actions.append(f'Checked #{obj["id"]} {subject}')
        return obj

    async def listing(self,path):
        data=await self.request_app('nextcloud_mcp_list_files',path=path)
        if not app_receipt.complete(data,data.get('files'),1000):raise ValueError('incomplete folder listing')
        return data['files']

    async def file(self,path,payload,directory):
        parts=directory.split('/')
        location='/'
        for j,part in enumerate(parts):
            listing=await self.listing(location)
            matches=[q for q in listing if q['name']==part]
            if len(matches)!=1:raise ValueError('folder missing')
            location=matches[0]['path']
            if str(location).strip('/')!='/'.join(parts[:j+1]):
                raise ValueError('unconfirmed document folder')
        dest=posixpath.join(location,posixpath.basename(path))
        entries=await self.listing(location)
        if any(q['path'].casefold()==dest.casefold() for q in entries):
            raise ValueError('file exists, refusing overwrite')
        async def current():
            entries=await self.listing(location)
            seen=[q for q in entries if q['path'].casefold()==dest.casefold()]
            if len(seen)!=1 or seen[0]['path']!=dest or int(seen[0]['size'])!=len(payload):
                raise ValueError('document store file missing or size changed')
            if 'nextcloud_mcp_download_file' not in self.names or len(payload)>65000:return
            try:
                reply=await self.request_app('nextcloud_mcp_download_file',path=dest)
            except ValueError:return
            return app_receipt.payload_matches(reply,payload)
        push=lambda:self.request_app('nextcloud_mcp_upload_file',path=dest,
                                     content_base64=base64.b64encode(payload).decode('ascii'))
        exact,lost=await app_receipt.observe_once(push,current,
                          lambda observed,reply:observed is True or (reply is not None and observed is None))
        detail='checked the returned bytes' if exact else f'checked listing and length only ({len(payload)} bytes)'
        self.actions.append(f'Filed {dest} and {detail}')
        return dest

    async def resolve(self,case,note):
        def same(q):
            return all(q.get(k)==case.get(k) for k in ('id','project_id','status','subject','description'))
        async def current():return await self.details(case['id'])
        before=await current()
        if not same(before) or before.get('is_closed') or before.get('status')=='Closed':
            raise ValueError('concurrent case change or prior closure')
        statuses=await self.rows('openproject_mcp_list_statuses','statuses')
        ready=[r for r in statuses if r.get('is_closed') and r.get('name')=='Closed']
        if len(ready)!=1:raise ValueError('unresolved closure code')
        old=case.get('description') or ''
        revision=old.rstrip()+'\n\nDecision record\n'+note
        await self.request_app('openproject_mcp_add_comment',work_package_id=case['id'],comment=note)
        if not same(await current()):raise ValueError('case changed while adding the comment')
        push=lambda:self.request_app('openproject_mcp_update_work_package',work_package_id=case['id'],
                                status_id=ready[0]['id'],done_ratio=100,description=revision)
        def checked(after,reply):
            return (after.get('status')=='Closed' and after.get('subject')==case.get('subject')
                    and plain(after.get('description'))==plain(revision))
        await app_receipt.observe_once(push,current,checked)
        self.actions.append(f'Read back disposition and Closed status on #{case["id"]}')

    async def finish(self,m,path):
        ins=self.request
        if not self.project or not getattr(m,'queue_note',''):raise ValueError('no project-specific review note')
        if re.search(r'open one work package',ins,re.I):
            tag=re.search(r'PXA-\d{4}-\d+',ins)[0]
            key='Pre-PTO backfeed hold' if 'backfeed' in ins.lower() else 'Permission to Operate hold'
            site=getattr(m,'site','')
            await self.add_task((f'{tag} • {site} • {key}').strip(),m.queue_note+' Review: '+posixpath.basename(path))
        elif re.search('document store',ins,re.I) and re.search('close the case',ins,re.I):
            if getattr(self,'unresolved',None):raise ValueError('unresolved installed equipment identity')
            payload=await self.agent.session.read_file(path)
            batch=hasattr(m,'batch')
            directory='Commissioning/Municipal' if batch else 'Correspondence'
            dest=await self.file(path,payload,'DER_Program/'+directory)
            ids=[]
            if batch:
                case=m.case
                for site in m.unlisted:
                    note=(f'{site.name}, {site.cover}. Commissioning to schedule before PTO under the current CEL '
                        f'non-carriage determination in #{case["id"]}. Customer or qualified agent to perform the '
                        'IEEE 1547.1 protection and anti-islanding tests. Utility engineer to witness, sign and '
                        'file results. Confirm completed construction, test plan, settings, calibration and site-ready '
                        'evidence first. Arrange live telemetry before release. See '+dest)
                    sub=await self.add_task('Schedule witness test • '+site.name+' • '+site.cover,note)
                    ids.append(sub['id'])
                await self.refresh()
                expected={s.name for s in m.unlisted}
                present=[r for r in self.jobs if r['id']!=case['id'] and
                    re.search('witness.test',r['subject'],re.I) and any(s.name in r['subject'] for s in m.batch)]
                actual={s.name for r in present for s in m.batch if s.name in r['subject']}
                if expected!=actual or len(present)!=len(expected):raise ValueError('scheduling reconciliation')
            elif 'pre-application' in ins.lower():
                tag=re.search(r'ALN-\d+',ins)[0]
                case=self.assignment(re.escape(tag)+r'.*pre.application')
                sub=await self.add_task(f'{tag} • Hosting capacity map maintenance and pre-application follow-up',
                   f'Follow-up to #{case["id"]}. '+m.queue_note+' Response: '+dest)
                ids.append(sub['id'])
            else:raise ValueError('unsupported case workflow')
            for pk in ids:
                await self.request_app('openproject_mcp_create_relation',from_id=case['id'],to_id=pk,
                                       relation_type='relates',description='Follow-up to filed determination')
            await self.resolve(case,m.queue_note+' Filed '+dest+'. Related items: '+', '.join('#'+str(k) for k in ids)+'.')
        else:raise ValueError('no supported action instruction')
        return '. '.join(self.actions)+'.'


def app_job(ins):
    return re.search(r'openproject|case tracking|scheduling item|document store|commissioning wiki',ins,re.I)
