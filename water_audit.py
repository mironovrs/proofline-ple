"""Independent field checks for points, control bands and retained chemical additions."""
from collections import defaultdict
from fractions import Fraction
import math
import re


_ID = r'[A-Za-z0-9]+(?:[./_-][A-Za-z0-9]+)*'


def drain_label(drawing):
    """Read the actual device tag without absorbing the following dimension or comma."""
    found = set(re.findall(r'\bDRAIN[ \t]*:?[ \t]+('+_ID+r')(?=[,;: \t\r\n)]|$)',
                           drawing, re.IGNORECASE))
    if len(found) != 1:
        raise ValueError('missing or ambiguous drain label')
    return found.pop()


def _same(got, needed, places=6):
    if not math.isclose(float(got), needed, abs_tol=.501*10**(-places), rel_tol=1e-12):
        raise ValueError('inconsistent treatment or sampling quantity')


def water_windows(schedule, water):
    """Reconstruct rolling and calendar peaks solely from printed activities."""
    from rolling import envelope
    usage=[]
    for r in schedule:
        draw,start,stop=(Fraction(str(r[k])) for k in ('water_draw_gal','start_h','finish_h'))
        if draw<0 or start<0 or stop<=start:
            raise ValueError('water activity timing')
        if draw:
            rate=draw/(stop-start)
            usage.append((start,stop,rate,rate))
    if not usage:
        raise ValueError('no water draws')
    day=Fraction(24)
    span=Fraction(),day*math.ceil(max(r[1] for r in usage)/day)
    calendar=envelope(usage,span,day,day)
    sliding=envelope(usage,span,day)
    if (abs(calendar['maximum'][0]-max(water.values()))>.0001 or
        abs(calendar['total']-sum(water.values()))>.0001):
        raise ValueError('calendar peak or total differs from water ledger')
    return tuple(map(float,calendar['maximum']+sliding['maximum']))


def peak_note(schedule,water):
    daily,h,rolling,t=water_windows(schedule,water)
    return (f'The largest calendar draw is {daily:,.2f} gal on day {round(h/24)}. '
            f'The largest draw in a moving 24-hour period is {rolling:,.2f} gal '
            f'from hour {t:.4f} to {t+24:.4f}. '
            'The supply allocation and charges use calendar totals. '
            'The moving total informs delivery planning and assumes steady draw during each activity.')


def check_points(rows, groups, c, limits):
    """Match the point, comparison sense, threshold and units on the exported log."""
    by_key = {}
    for r in rows:
        circuit = r['circuit_id']
        point = limits['manhole'] if r['gate'] == 'DISCHARGE' else groups[circuit]['drain']
        if r['sample_point_tag'] != point or not re.fullmatch(_ID, point):
            raise ValueError('sampling station differs from drawing or authorization')
        key = circuit, r['gate'], r['parameter'], r['threshold_op']
        if key in by_key or not r['basis_doc'] or not r['basis_clause'] or not r['method']:
            raise ValueError('missing authority or ambiguous acceptance condition')
        by_key[key] = r
    for circuit, g in groups.items():
        def limit(gate, parameter, sense, threshold, unit):
            row = by_key.pop((circuit, gate, parameter, sense), None)
            if row is None or row['units'] != unit:
                raise ValueError('missing control, wrong direction or incompatible units')
            _same(row['threshold_value'], threshold)
            return row
        limit('RINSE','conductivity','<=',c['cond_max'],'microS/cm')
        for sense, value, discharge in zip(('>=','<='), c['ph_window'],limits['ph_range'],strict=True):
            limit('RINSE','pH',sense,value,'pH')
            limit('DISCHARGE','pH',sense,discharge,'pH')
        limit('DISCHARGE','temperature','<=',limits['temp'],'degF')
        limit('DISCHARGE','total suspended solids','<=',limits['solids'],'mg/L')
        for name, value in limits['metals'].items():
            limit('DISCHARGE',name+' total','<=',value,'mg/L')
        for gate, band in [('PASSIVATION',c['silica_film']),('TURNOVER',c['silica'])]:
            limit(gate,'inhibitor residual as SiO2','>=',band[0],'ppm')
        if g['copper']:
            limit('TURNOVER','tolyltriazole','>=',c['azole'],'ppm')
        bacteria = limit('TURNOVER','total aerobic bacteria','upper limit',c['bacteria'],'CFU/mL')
        if 'exclusive' not in bacteria['method'].lower():
            raise ValueError('strict limit needs an explicit boundary rule')
    if by_key:
        raise ValueError('unexpected acceptance rows')


def check_additions(rows, groups, products, c):
    """Recover residuals from active mass. This procedure only covers retained films.

    The volume basis is the treated system, including components on temporary
    bypass. A volumetric cleaner cannot be interpreted as a residual.
    """
    used = defaultdict(dict)
    for r in rows:
        cid, stage = r['circuit_id'], r['stage']
        p = products[r['product_id']]
        role = p['role']
        key = stage, role
        if key in used[cid]:
            raise ValueError('duplicate chemical role')
        used[cid][key] = r
    if set(groups) != set(used):
        raise ValueError('missing or unexpected chemical scope')
    for cid, g in groups.items():
        volume = g['system']
        expected = {('CHEM_CLEAN','cleaner'), ('CHEM_CLEAN','dispersant')}
        for stage in ['PASSIVATE','FINAL_FILL']:
            expected.add((stage,'inhibitor'))
            if g['copper']:
                expected.add((stage,'azole'))
        if set(used[cid]) != expected or not volume > 0:
            raise ValueError('incomplete chemical program')
        film = {}
        for (stage,role), r in sorted(used[cid].items(), key=lambda t:t[0][0]=='FINAL_FILL'):
            p = products[r['product_id']]
            _same(r['basis_volume_gal'],volume)
            if p['unit']!=r['product_unit'] or r['active_species']!=(p['species'] or ''):
                raise ValueError('inconsistent product units or species')
            qty = float(r['product_quantity'])
            if not 0 <= qty < math.inf:
                raise ValueError('invalid addition')
            low,high = float(r['ph_target_lo']),float(r['ph_target_hi'])
            if not 0 <= low <= high <= 14:
                raise ValueError('invalid control band')
            if role=='cleaner':
                nums = re.findall(r'([\d.,]+)\s*gal\b',p['application'],re.I)
                a, b = [float(v.replace(',','')) for v in nums]
                if r['target_ppm']!='' or p['unit']!='gal' or b<=0:
                    raise ValueError('cleaner dose basis')
                _same(qty,a*volume/b,8)
                continue
            density = p['density'] if p['unit']=='gal' else 1. if p['unit']=='lb' else 0
            active = p['fraction']*density/100
            target = float(r['target_ppm'])
            if not 0 < active < math.inf or not 0 < target < math.inf:
                raise ValueError('invalid residual or mass yield')
            retained = 0.
            if role=='dispersant':
                _same(target,c['polymer'])
            elif stage=='PASSIVATE':
                band = c['silica_film'] if role=='inhibitor' else c['azole_film']
                if not (band[0]<=target<=band[1] and band[2]<=low<=high<=band[3]
                        and band[4]<=float(r['hold_days'])<=band[5]):
                    raise ValueError('film residual, pH or time outside limits')
                film[r['product_id']] = target
            else:
                retained = film.get(r['product_id'])
                mn, mx = c['silica'] if role=='inhibitor' else (c['azole'],math.inf)
                if (retained is None or not mn<=target<=mx or target<retained or
                    not c['service'][0]<=low<=high<=c['service'][1] or
                    (g['aluminium'] and high>c['service_limit'])):
                    raise ValueError('incompatible top-up')
            # Compare mass in pounds, allowing only the final printed amount to round.
            need = (target-retained)*volume*c['density']/1_000_000
            if not math.isclose(qty*active,need,abs_tol=5.01e-9*active,rel_tol=1e-12):
                raise ValueError('retained active mass or product addition mismatch')
