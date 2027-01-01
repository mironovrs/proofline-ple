"""Temporary works calculation and programme generation for tabular frame packages.
Research use only. No engineering certification or authorization to perform work.
"""
import math
import re
from collections import defaultdict
from issue import records,bundle,reopen
from schedule import Use,Block,optimize,replay

INPUTS = {
 'catalogue':'concrete_mix_schedule scaffold_catalogue scaffold_components scaffold_duty_classes shoring_catalogue shoring_grid_options',
 'model':'zone_schedule slab_schedule storey_schedule',
 'programme':'activity_list precedence_index zone_work_schedule',
 'site':'crane_chart crane_standing_positions existing_occupation overhead_services power_line_clearance_table_A',
}


def indexed(rows,key):
    result={r[key]:r for r in rows}
    if len(result)!=len(rows):
        raise ValueError('duplicate index '+key)
    return result


def estimate_grid(z,spacing):
    # Centre the first and last post within half a tributary width of each edge.
    return math.ceil((float(z['x1_ft'])-float(z['x0_ft']))/spacing)*math.ceil(
        (float(z['y1_ft'])-float(z['y0_ft']))/spacing)


def interpolate(chart,r):
    points=sorted((float(x['radius_ft']),float(x['rated_capacity_lb'])) for x in chart)
    if r<=points[0][0]:
        return points[0][1]
    for (a,y),(b,z) in zip(points,points[1:]):
        if a<=r<=b:
            return y+(z-y)*(r-a)/(b-a)
    return 0.


class Frame:
    def __init__(self,source,procedure):
        self.rows=source
        self.procedure=procedure
        self.doc=re.match(r'#\s+([A-Za-z0-9_-]+)',procedure).group(1)
        self.rules={r['parameter']:float(r['value']) for r in source['parameters']}
        self.zones=indexed(source['zone_schedule'],'zone_id')
        self.jobs=indexed(source['zone_work_schedule'],'zone_lift')
        self.acts=indexed(source['activity_list'],'activity_id')
        self.mixes=indexed(source['concrete_mix_schedule'],'mix_id')
        self.occupied={r['zone_lift'] for r in source['existing_occupation'] if r['space_below_in_use'].lower()=='yes'}
        self.slabs={(r['level'],r['zone']):r for r in source['slab_schedule']}
        self.works=defaultdict(dict)
        for act in self.acts.values():
            self.works[act['zone_lift']][act['activity_type']]=act
        self.deps={k:set(filter(None,re.split(r'[;,]\s*',a['predecessors']))) for k,a in self.acts.items()}
        for edge in source['precedence_index']:
            self.deps[edge['successor']].add(edge['predecessor'])
        self.by_lift={}
        self.blocks=[]
        self.caps={name:self.rules[key] for name,key in [
            ('soffit','shoring_stock_sf'),('face','scaffold_stock_ft'),
            ('laydown','laydown_capacity_units'),('gangs','crew_cap'),
            ('crane','crane_shift_hours'),('cores','egress_cores_shored_max')]}
        self.prepare()

    def prepare(self):
        for k,r in self.jobs.items():
            mix=self.mixes[r['mix_id']]
            a=self.works[k]
            after=set()
            times={}
            pending=list(a)
            while pending:
                for kind in pending:
                    act=a[kind]
                    local=set()
                    for pre in self.deps[act['activity_id']]:
                        pred=self.acts[pre]
                        if pred['zone_lift']!=k:
                            after.add(pred['zone_lift'])
                        else:
                            local.add(pred['activity_type'])
                    if not local.issubset(times):continue
                    start=max([times[q][1] for q in local]+[0])
                    if kind=='STRK':
                        start=max(start,times['POUR'][1]+int(mix['strike_days']))
                    times[kind]=(start,start+int(act['duration_days']))
                    pending.remove(kind)
                    break
                else:
                    raise ValueError('cycle within lift')
            self.by_lift[k]=times
            end=max(b for _,b in times.values())
            release=times['POUR'][1]+int(mix['full_strength_days'])
            area=float(r['area_sf'])
            start_shore=times['SHOR'][0]
            stop_shore=times['STRK'][1]
            demands=[
                Use('soffit',start_shore,stop_shore,area),
                Use('soffit',stop_shore,release,area*self.rules['reshore_stock_fraction']),
                Use('face',times['SCAF'][0],times['SCST'][1],float(r['face_length_ft'])),
                Use('laydown',start_shore,times['POUR'][1],float(r['laydown_units']))]
            if self.zones[r['zone']]['stair_core'].lower()=='yes':
                demands.append(Use('cores',start_shore,stop_shore,1))
            for kind,(first,stop) in times.items():
                demands.extend([Use('crane',first,stop,float(a[kind]['crane_hours'])/(stop-first)),
                                Use('gangs',first,stop,1)])
            self.blocks.append(Block(k,end,after,demands))

    def crane(self,r,z):
        x=(float(z['x0_ft'])+float(z['x1_ft']))/2
        y=(float(z['y0_ft'])+float(z['y1_ft']))/2
        approach=self.rules['table_a_min_approach_ft']
        for line in self.rows['overhead_services']:
            kv=float(line['nominal_voltage_kv'])
            for row in self.rows['power_line_clearance_table_A']:
                if kv<=float(row['voltage_band_kv'].split()[-1]):
                    approach=max(approach,float(row['min_clearance_ft']))
                    break
            else:
                raise ValueError('line outside clearance table')
        options=[]
        for stand in self.rows['crane_standing_positions']:
            d=math.hypot(x-float(stand['x_ft']),y-float(stand['y_ft']))
            capacity=interpolate(self.rows['crane_chart'],d)
            limit=min(float(stand['max_radius_ft']),float(stand['distance_to_power_line_ft'])-approach)
            if d<=limit and capacity>=float(r['heaviest_pick_lb']):
                options.append((d,stand['position_id'],capacity,limit))
        radius,name,capacity,limit=min(options)
        return dict(position=name,radius_ft=round(radius,5),rated_capacity_lb=round(capacity,4),
                    encroachment_option='option3',min_approach_ft=approach,
                    demarcated_radius_ft=min(limit,math.ceil(radius)+2))

    def scaffold(self,r,duty):
        rules=self.rules
        h=float(r['scaffold_height_ft'])
        face=float(r['face_length_ft'])
        classes=indexed(self.rows['scaffold_duty_classes'],'duty_class')
        load=float(classes[duty]['maximum_intended_load_lb_per_bay'])
        plank=next(c for c in self.rows['scaffold_components'] if 'plank' in c['description'].lower())
        capacity=float(plank['ultimate_capacity_lb'])
        width=float(plank['width_in'])
        dead=float(plank['weight_lb'])
        required=rules['scaffold_capacity_factor']*load
        minimum=max(math.ceil(required/(capacity-dead)),math.ceil(rules['platform_min_width_in']/width))
        options=[]
        for system in self.rows['scaffold_catalogue']:
            base=float(system['base_width_ft'])
            run=float(system['bay_length_ft'])
            step=float(system['frame_height_ft'])
            if run>float(plank['length_ft']) or minimum*width>base*12:continue
            n=math.floor(base*12/width)
            if n<minimum:continue
            bays=math.ceil(face/run)
            lifts=math.ceil(h/step)
            frames=lifts*(bays+1)
            decks=max(1,math.ceil(h/rules['rest_platform_interval_ft']))
            planks=n*bays*decks
            guardrails=(bays+2)*decks
            ratio=rules['height_to_base_ratio_limit']
            ties=[]
            columns=0
            if h/base>ratio:
                span=rules['tie_interval_narrow_ft' if base<=3 else 'tie_interval_wide_ft']
                first=step*max(1,round(base*ratio/step))
                increment=step*max(1,math.floor(span/step))
                ties=[min(first,step*math.floor(h/step))]
                while h-ties[-1]>base*ratio and ties[-1]+step<=h:
                    ties.append(min(ties[-1]+increment,step*math.floor(h/step)))
                columns=1+math.ceil(bays*run/rules['tie_horizontal_interval_max_ft'])
            anchors=columns*len(ties)
            dead_weight=frames*float(system['frame_weight_lb'])+planks*dead
            leg=(dead_weight+required*bays)/(2*(bays+1))
            if leg>float(system['leg_ultimate_lb']):continue
            service=(dead_weight+load*bays)/(2*(bays+1))
            area=max(2.,math.ceil(service/rules['allowable_bearing_psf']*2)/2)
            tie=next(c for c in self.rows['scaffold_components'] if 'tie' in c['description'].lower())
            price=(frames*float(system['frame_cost_units'])+planks*float(plank['cost_units'])
                   +float(tie['cost_units'])*anchors+guardrails)
            result=dict(system=system['system'],base_width_ft=base,bays=bays,frame_lifts=lifts,
                        frames=frames,planks_per_bay=n,platform_width_in=n*width,platform_capacity_lb=n*capacity,
                        platform_levels=decks,planks=planks,guardrails=guardrails,
                        guardrail_height_in=(rules['guardrail_min_height_in']+rules['guardrail_max_height_in'])/2,
                        height_ft=h,height_to_base_ratio=round(h/base,5),tie_levels_ft=ties,tie_columns=columns,
                        ties=anchors,maximum_intended_load_lb=load,front_edge_gap_in=min(9.,rules['platform_front_edge_max_in']),
                        front_edge_guardrail='no',mudsill='yes',mudsill_area_per_leg_sf=area,
                        bearing_pressure_psf=round(service/area,4),access_means='stair_tower',fall_protection='both',
                        duty=duty,plank_overhang_in=round(6*(float(plank['length_ft'])-run),3),
                        access_to_cantilever='blocked by end guardrail',plank_restraint='positive mechanical fastening')
            options.append((price,result))
        return min(options,key=lambda pair:pair[0])[1]

    def design_lift(self,k,times):
        r=self.jobs[k]
        z=self.zones[r['zone']]
        slab=self.slabs[r['level'],r['zone']]
        rules=self.rules
        busy=k in self.occupied
        bucket='bucket' in slab['placement_method'].lower()
        load=float(slab['self_weight_psf'])+rules['formwork_psf']+rules['live_load_bucket_psf' if bucket else 'live_load_pump_psf']
        if busy:load+=rules['protective_deck_psf']
        length=float(r['clear_height_ft'])-rules['form_assembly_depth_ft']
        posts=[]
        for shore in self.rows['shoring_catalogue']:
            if shore['post_type'].startswith('RS') or float(shore['max_extension_ft'])<length:
                continue
            for opt in self.rows['shoring_grid_options']:
                d=float(opt['spacing_ft'])
                value=load*d*d
                if value>float(shore['rated_capacity_lb']):continue
                qty=estimate_grid(z,d)
                cost=qty*float(shore['cost_units'])
                posts.append((cost,qty,d,value,shore['post_type'],float(shore['rated_capacity_lb'])))
        price,qty,d,value,tag,capacity=min(posts)
        sh=dict(post_type=tag,spacing_ft=d,posts=qty,design_load_per_post_lb=round(value,5),
                required_extension_ft=round(length,5),design_psf=round(load,4),protective_deck=busy)
        re_install=times['STRK'][0]
        release=times['POUR'][1]+int(self.mixes[r['mix_id']]['full_strength_days'])
        reshore=dict(required='yes',posts=estimate_grid(z,rules['reshore_spacing_ft']),
                     install_day=re_install,remove_day=release,spacing_ft=rules['reshore_spacing_ft'])
        demand=max(rules['construction_wind_psf']*float(r['wind_exposed_sf']),
                   rules['notional_lateral_fraction']*load*float(r['area_sf']))
        brace=next(c for c in self.rows['scaffold_components'] if 'brace' in c['description'].lower())
        per=float(brace['ultimate_capacity_lb'])
        count=math.ceil(demand/per)
        bracing=dict(lateral_system='temporary_bracing',braced_bays=count,capacity_lb=per*count)
        stability=dict(stage_id=k,zone=r['zone'],level=r['level'],lateral_system=bracing['lateral_system'],
                       demand_lb=round(demand,4),capacity_lb=per*count,verdict='pass')
        scaffold=self.scaffold(r,'heavy' if bucket else ('medium' if busy else 'light'))
        return dict(shoring=sh,reshore=reshore,scaffold=scaffold,bracing=bracing,crane=self.crane(r,z)),stability,capacity-value

    def register(self):
        from temporary_rules import inventory
        return inventory(self,self.rows.get('standards',{}))

    def solve(self,trials=96,seed=13,review='',plan=None):
        deadline=int(self.rules['programme_deadline_days'])
        starts,stats=plan or optimize(self.blocks,self.caps,deadline,trials,seed)
        stats.update(starts=starts)
        temporary={}
        sequence=[]
        checks=[]
        occupation=[]
        details=[]
        for k,r in self.jobs.items():
            t={kind:(starts[k]+a,starts[k]+b) for kind,(a,b) in self.by_lift[k].items()}
            tw,st,reserve=self.design_lift(k,t)
            temporary[k]=tw
            checks.append(st)
            face=tw['scaffold']
            for kind,act in self.works[k].items():
                a,b=t[kind]
                volume=float(r['area_sf'])*float(r['clear_height_ft'])
                if kind in {'SCAF','SCST'}:
                    volume=float(r['face_length_ft'])*face['base_width_ft']*face['height_ft']
                sequence.append(dict(activity_id=act['activity_id'],zone=r['zone'],level=r['level'],
                                     activity_type=kind,predecessors=act['predecessors'],duration_days=b-a,
                                     start_day=a,finish_day=b,crew=act['crew_type'],crane_hours=act['crane_hours'],
                                     workspace_volume_cf=round(volume,4)))
            crane_hours=round(sum(float(a['crane_hours']) for a in self.works[k].values()),5)
            occupation.append(dict(zone_lift=k,zone=r['zone'],level=r['level'],
                                   occupied_from_day=min(a for a,b in t.values()),
                                   occupied_to_day=max(b for a,b in t.values()),
                                   shored_from_day=t['SHOR'][0],shored_to_day=t['STRK'][1],
                                   crane_hours_total=crane_hours,laydown_units=r['laydown_units']))
            margins={'brace':st['capacity_lb']-st['demand_lb'],'shore':reserve,
                     'pick':tw['crane']['rated_capacity_lb']-float(r['heaviest_pick_lb'])}
            governing=min(margins,key=lambda name:margins[name]/{
                'brace':st['capacity_lb'],'shore':reserve+tw['shoring']['design_load_per_post_lb'],
                'pick':tw['crane']['rated_capacity_lb']}[name])
            details.append(f"| {r['zone']} | {k} | {face['duty']} | {governing} | {reserve:.1f} | {margins['brace']:.1f} | "
                           f"{margins['pick']:.1f} | {t['POUR'][1]} | {tw['reshore']['install_day']} | {tw['reshore']['remove_day']} |")
        sequence.sort(key=lambda r:(r['start_day'],r['activity_id']))
        stats['deadline']=deadline
        stats['caps']=self.caps
        stats['lifts']=len(temporary)
        stats['activities']=len(sequence)
        notes=self.notes(stats,details,review)
        output=bundle({'temporary_works.json':dict(designer='Proofline computational design study. Qualified designer review pending.',
                                                    drawing_reference='Issued zone, slab and storey schedules with '+self.doc,
                                                    zone_lifts=temporary),
                       'construction_sequence.csv':sequence,'stability_check.csv':checks,
                       'occupancy_report.csv':occupation,'method_note.md':notes,
                       'constraint_register.csv':self.register()})
        self.verify(output)
        return output,stats

    def verify(self,output):
        read=reopen(output)
        rows=indexed(read['construction_sequence.csv'],'activity_id')
        lifts=read['temporary_works.json']['zone_lifts']
        if rows.keys()!=self.acts.keys() or lifts.keys()!=self.jobs.keys():
            raise ValueError('incomplete coverage')
        by_zone=defaultdict(list)
        for k,row in rows.items():
            a,b=int(row['start_day']),int(row['finish_day'])
            if b-a!=int(self.acts[k]['duration_days']) or any(int(rows[pr]['finish_day'])>a for pr in self.deps[k]):
                raise ValueError('issued programme is inconsistent')
            by_zone[self.acts[k]['zone_lift']].append(a)
        starts={k:min(v) for k,v in by_zone.items()}
        for k,activities in self.works.items():
            for kind,r in activities.items():
                if int(rows[r['activity_id']]['start_day'])!=starts[k]+self.by_lift[k][kind][0]:
                    raise ValueError('time shift in export')
        return replay(self.blocks,self.caps,starts)

    def notes(self,stats,details,review):
        revision=re.search(r'revision\s+([A-Za-z0-9]+)',self.procedure,re.I)
        rev=(' revision '+revision[1]) if revision else ''
        retired=re.search(r'supersedes revision\s+(\w+)',self.procedure,re.I)
        older=('revision '+retired[1]) if retired else 'previous issue'
        schedule=re.search(r'revision\s+(\w+)\s+of the baseline programme',self.rows.get('intro',''),re.I)
        oldplan='revision '+schedule[1] if schedule else 'older issue'
        strike=sorted(set(int(m['strike_days']) for m in self.mixes.values()))
        clearance=self.rules['table_a_min_approach_ft']
        attribution=''
        cite=re.search(r'DOI\s+([0-9.]+/[\w.-]+)',self.rows.get('brief',''))
        if cite and 'LivingBIM' in self.rows['brief']:
            attribution=('\n\nGeometry credit. LivingBIM Dataset, DOI '+cite[1].rstrip('.')+
                         ' (https://creativecommons.org/licenses/by/4.0/). '
                         'The issued schedules were transformed into quantities and a new construction plan.')
        intro=f"""# Frame sequence and temporary works study

Simulation only. This package requires review, site confirmation and authorization by a qualified designer before any use.

## Record and decision

{self.doc}{rev} governs. It supersedes {self.doc} {older}. The superseded baseline programme ({oldplan}) is also out of force. Apply the issued parameter sheet and current adopted criteria where the two revisions conflict. The active completion limit is {stats['deadline']} days, the crane limit is {self.caps['crane']:g} hours per shift and the gang cap is {self.caps['gangs']:g}. Exclude unrelated facade works. Resolve quantities against the slab, storey and zone schedules. The partial geometry exports do not define the construction sequence.

I scheduled {stats['activities']} activities across {stats['lifts']} lifts. The last activity ends on day {stats['makespan']} against a day {stats['deadline']} deadline. The search compared {len(stats['samples'])} priority orders. It minimizes total completion days among on-time plans and reserves the crane evenly over the duration of each activity. A residual reservation continues after striking. Keep the affected area clear, maintain access to both escape routes, and restrict deliveries to the reserved laydown intervals.

## Load path and release

Size the shores using the wet slab, forms, placement load and protection deck over occupied areas. Compare the resulting tributary reaction with the catalogue rating at the required extension. Check the greater of exposed wind and the notional share of supported weight. Provide temporary braces independent of a neighbouring slab. Verify each brace connection and supporting structure before loading. Fit deck protection where occupancy continues. Check ties and guardrails before opening scaffold access. Only the stated bearing area is assumed. Confirm foundation conditions and install base plates and mudsills before erection.

I adopted early striking with simultaneous reshoring for every zone. Count curing from the end of placement. The mix schedule gives early-strike ages in days of {', '.join(map(str,strike))}. Require field evidence of strength before striking. Install reshores progressively at {self.rules['reshore_spacing_ft']:g} ft centres as shores are taken out, and retain them through the full-strength age of {self.rules['full_strength_days']:g} days. Suspend release if tests, loads or curing conditions disagree with the design basis.

Use the Table A option with at least {clearance:g} ft of clearance. Confirm line voltage with the utility, hold a pre-lift briefing, demarcate and limit swing, post a dedicated spotter and use nonconductive tag lines. Stop any lift before a line or load could cross the limit. Keep loads away from openings and confirm floor capacity. Provide a stair tower, protected landings and handrails. Fully deck the working width and close residual gaps with fitted infill. Secure the planks to the bearers. Overlap only on supports, block access to projecting ends with end guardrails, and check the infill, stair and tie details with the designer.

## Daily peaks and limits

"""
        resource='\n'.join(f"* {k} reached {v:g} of {self.caps[k]:g}." for k,v in stats['peaks'].items())
        risk=('\n\n## Open review items\n\n'+review.strip()[:1200]) if review else ''
        return intro+resource+risk+"""

## Governing constraint and margin by zone

The governing constraint for each zone at each level is the smallest relative reserve among three checks. For the shore it is the catalogue rating less the design pressure times spacing squared. For bracing it is installed capacity less the larger of wind and notional lateral demand. For the crane pick it is the interpolated chart value less lifted load. Divide each margin by its own capacity to select the controlling constraint. The table gives absolute margins in pounds and shows the pour finish, strike with reshore installation, and reshore release in programme days. The finish day is excluded.

| Zone | Lift | Duty | Governing | Shore lb | Brace lb | Pick lb | Pour | Strike | Release |
|---|---|---|---|---:|---:|---:|---:|---:|---:|
"""+'\n'.join(details)+attribution+'\n'
