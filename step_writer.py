"""Small IFC4 writer for the swept-solid subset. Coordinates are always in metres."""
import hashlib
import json
import math
import re


def literal(s):
    if not str(s).isascii() or any(ord(c) < 32 for c in str(s)):
        raise ValueError('use ASCII STEP labels')
    return "'" + str(s).replace("'", "''").replace(chr(92), chr(92)*2) + "'"


def scalar(x):
    if not math.isfinite(float(x)):
        raise ValueError('nonfinite dimension')
    return format(float(x), ".7f").rstrip('0')


def group(refs):
    return '(' + ','.join(refs) + ')'


def guid(label):
    digits = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz_$"
    v = int.from_bytes(hashlib.sha256(label.encode()).digest()[:16], 'big')
    return literal(''.join(digits[(v >> (6*i)) & 63] for i in reversed(range(22))))


class Model:
    def add(self, name, *args):
        ref = '#' + str(len(self.lines)+1)
        self.lines.append(ref+'=IFC'+name.upper()+group(args)+';')
        return ref

    def point(self, *xyz):
        return self.add('CartesianPoint', group(map(scalar, xyz)))

    def __init__(self, label):
        self.lines = []
        self.label = label
        origin = self.add('Axis2Placement3D',self.point(0,0,0),'$','$')
        self.up = self.add('Direction','(0.,0.,1.)')
        self.context = self.add('GeometricRepresentationContext','$',literal('Model'),'3',
                                '0.00001',origin,'$')
        self.body = self.add('GeometricRepresentationSubContext', literal('Body'),
                             literal('Model'), '*','*','*','*',self.context,'$','.MODEL_VIEW.','$')
        units = self.add('UnitAssignment',group(
            self.add('SIUnit','*','.'+kind+'UNIT.','$','.'+measure+'.')
            for kind,measure in [('LENGTH','METRE'),('AREA','SQUARE_METRE'),('VOLUME','CUBIC_METRE')]))
        project = self.add('Project',guid('project:'+label),'$',literal(label),'$','$','$','$',
                           group([self.context]),units)
        self.site = self.add('Site',guid('land:'+label),'$',literal('Site'),'$','$','$','$','$',
                             '.ELEMENT.','$','$','$','$','$')
        self.aggregate(project,[self.site])
        self.buildings = []

    def aggregate(self, parent, children):
        self.add('RelAggregates',guid('aggregation:'+parent),'$','$','$',parent,group(children))

    def properties(self, element, name, pairs):
        ids = [self.add('PropertySingleValue',literal(k),'$',value,'$') for k,value in pairs]
        prop = self.add('PropertySet',guid(name+element),'$',literal(name),'$',group(ids))
        self.add('RelDefinesByProperties',guid('link:'+prop),'$','$','$',group([element]),prop)

    def building(self, key, kind, phase, vertices, height, storeys):
        if len(vertices)<3 or height<0:
            raise ValueError('invalid massing')
        coords=[self.point(*p) for p in vertices]
        boundary = self.add('Polyline',group(coords+coords[:1]))
        profile = self.add('ArbitraryClosedProfileDef','.AREA.','$',boundary)
        depth=height or 0.3
        base=self.add('Axis2Placement3D', self.point(0,0,height-depth),'$','$')
        solid=self.add('ExtrudedAreaSolid',profile,base,self.up,scalar(depth))
        shape=self.add('ShapeRepresentation',self.body,literal('Body'),literal('SweptSolid'),group([solid]))
        body=self.add('ProductDefinitionShape','$','$',group([shape]))
        item=self.add('Building',guid('building:'+key),'$',literal(key),'$','$','$',body,'$',
                      '.ELEMENT.','$','$','$')
        self.buildings.append(item)
        pairs=[('LayoutId','IFCTEXT('+literal(key)+')'),('LayoutType','IFCTEXT('+literal(kind)+')'),
               ('Phase','IFCINTEGER('+str(int(phase))+')')]
        if storeys:
            if height<=0 and storeys>1:
                raise ValueError('storeys below grade unsupported')
            floors=[]
            for j in range(storeys):
                tag=key+' / '+str(j+1)
                floors.append(self.add('BuildingStorey',guid('floor:'+tag),'$',literal(tag),
                                       '$','$','$','$','$','.ELEMENT.',scalar(j*height/storeys)))
            self.aggregate(item,floors)
            area=abs(sum(x*y1-y*x1 for (x,y),(x1,y1) in zip(vertices,vertices[1:]+vertices[:1])))/2
            pairs.append(('GrossFloorAreaM2','IFCREAL('+scalar(area*storeys)+')'))
        self.properties(item,'DCD_Layout',pairs)

    def finish(self, payload):
        if not self.buildings:
            raise ValueError('empty design')
        self.aggregate(self.site,self.buildings)
        js=json.dumps(payload,allow_nan=False,separators=(',',':'))
        self.properties(self.site,'DCD_Networks',[('json','IFCTEXT('+literal(js)+')')])
        header=["ISO-10303-21;","HEADER;","FILE_DESCRIPTION(('ViewDefinition [CoordinationView]'),'2;1');",
                "FILE_NAME('model.ifc','2000-01-01T00:00:00',('Proofline'),('Independent'),'Proofline','Proofline','');",
                "FILE_SCHEMA(('IFC4'));","ENDSEC;","DATA;"]
        return '\n'.join(header+self.lines+['ENDSEC;','END-ISO-10303-21;','']).encode('ascii')


def readback(contents):
    """Reconstruct geometry from this writer's STEP subset without using Python objects from the design."""
    data=contents.decode('ascii').split('\nDATA;\n',1)[1]
    if not data.endswith('ENDSEC;\nEND-ISO-10303-21;\n'):
        raise ValueError('missing STEP trailer')
    db={}
    for row in data.splitlines()[:-2]:
        token,name,args=re.fullmatch(r'(#\d+)=IFC([A-Z0-9_]+)\((.*)\);',row).groups()
        if token in db:
            raise ValueError('duplicate entity')
        db[token]=(name,args)
    def fields(ref,kind):
        name,body=db[ref]
        if name!=kind:
            raise ValueError(f'expected {kind}, got {name}')
        return body
    def refs(args):
        return re.findall(r'#\d+',re.sub(r"'(?:''|[^'])*'","",args))
    def point(ref):
        return tuple(float(x) for x in fields(ref,'CARTESIANPOINT').strip('()').split(','))
    def string(s):
        return s.split("'",1)[-1].rsplit("'",1)[0].replace("''","'").replace(chr(92)*2,chr(92))
    buildings={}
    props={}
    children={}
    for t,(name,body) in db.items():
        if any(ref not in db for ref in refs(body)):
            raise ValueError(f'dangling reference in {t}')
        if name=='RELDEFINESBYPROPERTIES':
            member,pset=refs(body)
            attrs=props.setdefault(member,{})
            for ref in refs(fields(pset,'PROPERTYSET')):
                key,rest=fields(ref,'PROPERTYSINGLEVALUE').split(',$,',1)
                value=rest.split('(',1)[1].rsplit(')',1)[0]
                attrs[string(key)]=string(value)
        if name=='RELAGGREGATES':
            parent,*grouped=refs(body)
            children[parent]=grouped
    project,=[key for key,v in db.items() if v[0]=='PROJECT']
    if len(fields(project,'PROJECT').split(','))<9:
        raise ValueError('incomplete project')
    units=fields(refs(db[project][1])[-1],'UNITASSIGNMENT')
    if not any(fields(x,'SIUNIT')=='*,.LENGTHUNIT.,$,.METRE.' for x in refs(units)):
        raise ValueError('length unit is not metres')
    site,=children[project]
    for key in children[site]:
        product,=refs(fields(key,'BUILDING'))
        representation,=refs(fields(product,'PRODUCTDEFINITIONSHAPE'))
        _,solid=refs(fields(representation,'SHAPEREPRESENTATION'))
        extrusion=fields(solid,'EXTRUDEDAREASOLID')
        profile,axis,direction=refs(extrusion)
        if fields(direction,'DIRECTION')!='(0.,0.,1.)':
            raise ValueError('expected vertical extrusion')
        base=point(refs(fields(axis,'AXIS2PLACEMENT3D'))[0])[2]
        top=base+float(extrusion.rsplit(',',1)[1])
        outer,=refs(fields(profile,'ARBITRARYCLOSEDPROFILEDEF'))
        polygon=[point(ref) for ref in refs(fields(outer,'POLYLINE'))]
        if polygon[0]!=polygon[-1] or top<=base:
            raise ValueError('open or degenerate body')
        floors=[float(fields(j,'BUILDINGSTOREY').rsplit(',',1)[-1]) for j in children.get(key,[])]
        if len(set(floors))!=len(floors) or any(z<base or z>top for z in floors):
            raise ValueError('floor levels')
        attributes=props[key]
        buildings[attributes['LayoutId']]=dict(vertices=polygon[:-1],elevation=top,
                                              attributes=attributes,levels=floors)
    return buildings,json.loads(props[site]['json'])
