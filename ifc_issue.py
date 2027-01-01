"""Build an IFC4 coordination model using deterministic absolute set-out in project units."""
import json
from pathlib import Path
import sys
import uuid
import math
import ifcopenshell as ifc


TYPES={
    'Rack':('IfcFurniture','USERDEFINED'),
    'CRAH':('IfcUnitaryEquipment','AIRHANDLER'),
    'PDU':('IfcElectricDistributionBoard','DISTRIBUTIONBOARD'),
    'Column':('IfcColumn','COLUMN'),
    'Sprinkler':('IfcFireSuppressionTerminal','SPRINKLER'),
    'ContainmentDoor':('IfcDoor','DOOR'),
    'ContainmentRoof':('IfcPlate','SHEET'),
    'AccessFloor':('IfcSlab','FLOOR'),
    'Tap':('IfcBuildingElementProxy','USERDEFINED'),
    'Tray':('IfcCableCarrierSegment','CABLETRAYSEGMENT'),
    'Busway':('IfcCableSegment','BUSBARSEGMENT'),
    'CHW':('IfcPipeSegment','RIGIDSEGMENT')
}


def guid(name):
    return ifc.guid.compress(uuid.uuid5(uuid.NAMESPACE_URL,'urn:coordination:'+name).hex)


def build(design):
    f=ifc.file(schema='IFC4')
    new=f.create_entity
    def point(*xyz):return new('IfcCartesianPoint',tuple(map(float,xyz)))
    def direct(x,y,z):return new('IfcDirection',(float(x),float(y),float(z)))
    X,Y,Z=direct(1,0,0),direct(0,1,0),direct(0,0,1)
    def place(at=(0.,0.,0.),axis=Z,ref=X):
        return new('IfcAxis2Placement3D',point(*at),axis,ref)
    def location(metres,turn=False,parent=None):
        # Equivalent to a placement matrix with SI translation, converted to mm at the IFC boundary.
        mm=tuple(1000.*v for v in metres)
        return new('IfcLocalPlacement',parent,place(mm,Z,direct(-1,0,0) if turn else X))
    ctx=new('IfcGeometricRepresentationContext',None,'Model',3,1e-5,place(),None)
    body=new('IfcGeometricRepresentationSubContext',ContextIdentifier='Body',ContextType='Model',
             ParentContext=ctx,TargetView='MODEL_VIEW')
    units=new('IfcUnitAssignment',[new('IfcSIUnit',None,'LENGTHUNIT','MILLI','METRE'),
        new('IfcSIUnit',None,'AREAUNIT',None,'SQUARE_METRE'),new('IfcSIUnit',None,'VOLUMEUNIT',None,'CUBIC_METRE')])
    project=new('IfcProject',GlobalId=guid('project'),Name='Data hall coordination',
                RepresentationContexts=[ctx],UnitsInContext=units)
    parent=project
    origin=None
    for cls,tag in [('IfcSite','Site'),('IfcBuilding','Data Hall'),('IfcBuildingStorey','Finished Floor')]:
        origin=location((0.,0.,0.),parent=origin)
        elt=new(cls,GlobalId=guid(tag),Name=tag,ObjectPlacement=origin,CompositionType='ELEMENT')
        new('IfcRelAggregates',GlobalId=guid(tag+'/aggregate'),RelatingObject=parent,RelatedObjects=[elt])
        parent=elt
    parent.Elevation=0.
    def properties(elt,tag,kind,values):
        props=[]
        for key,value in values.items():
            val=('IfcBoolean' if type(value)==bool else 'IfcInteger' if type(value)==int else
                 'IfcReal' if type(value)==float else 'IfcText' if len(value)>255 else 'IfcLabel')
            props.append(new('IfcPropertySingleValue',key,None,new(val,value),None))
        pset=new('IfcPropertySet',GlobalId=guid(tag+'/pset'),Name='Pset_DCM_'+kind,HasProperties=props)
        new('IfcRelDefinesByProperties',GlobalId=guid(tag+'/defines'),RelatedObjects=[elt],
            RelatingPropertyDefinition=pset)
    products=[]
    systems={}
    for item in design['items']+[design['floor']]:
        kind=item['kind']
        tag=item['tag']
        cls,enum=TYPES[kind]
        values=item['properties'].copy()
        values['Tag']=tag
        dx,dy,dz=map(float,item['size'])
        x,y,z=map(float,item['center'])
        placement=location((x/1000.,y/1000.,(z if 'Axis' in values else z-dz/2)/1000.),
                           item['turn'],origin)
        axis=values.get('Axis','Z')
        if axis=='X':pos=place((-dx/2,0.,0.),X,Y)
        elif axis=='Y':pos=place((0.,-dy/2,0.),Y,direct(-1,0,0))
        else:pos=place()
        length=dict(X=dx,Y=dy,Z=dz)[axis]
        if kind=='AccessFloor':
            polygon=item['outline']
            ring=[point(*xy) for xy in polygon]
            profile=new('IfcArbitraryClosedProfileDef','AREA',None,new('IfcPolyline',ring+[ring[0]]))
        elif kind in ('CHW','Sprinkler'):
            radius=values.get('OuterDiameter_mm',dx)/2
            profile=new('IfcCircleProfileDef','AREA',None,None,radius)
        else:
            width,depth=dict(X=(dy,dz),Y=(dx,dz),Z=(dx,dy))[axis]
            profile=new('IfcRectangleProfileDef','AREA',None,None,width,depth)
        solid=new('IfcExtrudedAreaSolid',profile,pos,Z,length)
        rep=new('IfcShapeRepresentation',body,'Body','SweptSolid',[solid])
        shape=new('IfcProductDefinitionShape',None,None,[rep])
        elt=new(cls,GlobalId=guid(tag),Name=tag,Tag=tag,PredefinedType=enum,ObjectType=kind,
                ObjectPlacement=placement,Representation=shape)
        if axis=='Z':
            values.update(Width_mm=dx,Depth_mm=dy,Height_mm=dz)
            if kind=='ContainmentDoor':elt.OverallWidth=dy;elt.OverallHeight=dz
        else:systems.setdefault(kind,[]).append(elt)
        properties(elt,tag,kind,values)
        products.append(elt)
    new('IfcRelContainedInSpatialStructure',GlobalId=guid('hall/contains'),RelatingStructure=parent,
        RelatedElements=products)
    for service,segments in systems.items():
        name={'Tray':'Telecom cable tray','CHW':'Chilled water','Busway':'Power distribution'}[service]
        system=new('IfcDistributionSystem',GlobalId=guid('system/'+service),Name=name,LongName=name,
                   PredefinedType={'Tray':'COMMUNICATION','CHW':'CHILLEDWATER','Busway':'ELECTRICAL'}[service])
        new('IfcRelAssignsToGroup',GlobalId=guid('assigned/'+service),
            RelatedObjects=segments,RelatingGroup=system)
    f.header.file_name.time_stamp='2000-01-01T00:00:00'
    f.header.file_name.name='coordination.ifc'
    f.header.file_name.author=('Coordination',)
    return f


if __name__=='__main__':
    design=json.loads(DATA)
    out=Path(sys.argv[1] if len(sys.argv)>1 else 'output/model.ifc')
    out.parent.mkdir(parents=True,exist_ok=True)
    model=build(design)
    model.write(str(out))
    out.with_name('reconciliation.json').write_text(json.dumps(design['reconcile'],indent=2),encoding='utf8')
    if '--validate' in sys.argv[2:]:
        import ifcopenshell.validate
        log=ifcopenshell.validate.json_logger()
        ifcopenshell.validate.validate(str(out),log,express_rules=True)
        if log.statements:raise ValueError(str(log.statements[:2]))
