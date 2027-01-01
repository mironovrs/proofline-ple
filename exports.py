"""Issue schedules and model-space drawings, then reopen them through separate readers."""
from datetime import datetime
import io
import math
from decimal import Decimal
import re
import textwrap

import ezdxf
import openpyxl
from openpyxl.styles import Alignment,Font,PatternFill,Border,Side
from openpyxl.utils import get_column_letter
from recordset import bounded_package


def clean(x):
    if hasattr(x,'item') and callable(x.item):x=x.item()
    if isinstance(x,float):
        if not math.isfinite(x):raise ValueError('nonfinite schedule cell')
        return round(x,7)
    if isinstance(x,Decimal):return float(x)
    return x


def schedule(raw,rows,formats=None,guide=None):
    """Keep the original tabs and columns. A filled issue can include its own concise reading guide."""
    book=openpyxl.load_workbook(bounded_package(raw),keep_links=False)
    if guide is not None and 'instructions' in book.sheetnames:
        page=book['instructions']
        if (page.max_column!=1 or page.max_row!=len(guide) or
                any(c.data_type=='f' or c.comment or c.hyperlink for c in page['A'])):
            raise ValueError('review format of owner instructions')
        for i,line in enumerate(guide,1):
            page.cell(i,1).value=line
            page.cell(i,1).alignment=Alignment(wrap_text=True,vertical='center')
            page.row_dimensions[i].height=40
        page.column_dimensions['A'].width=75
    planned={}
    for name,records in rows.items():
        sheet=book[name]
        keys=[str(c.value) for c in sheet[1]]
        if not records:raise ValueError('no entries for '+name)
        if 'register' in name.casefold():
            planned[name]=(tuple(keys),[])
        sheet.freeze_panes='A2'
        sheet.sheet_view.showGridLines=False
        sheet.sheet_properties.pageSetUpPr.fitToPage=True
        sheet.page_setup.fitToWidth=1
        sheet.page_setup.fitToHeight=0
        sheet.page_setup.orientation='landscape'
        sheet.print_title_rows='1:1'
        sheet.sheet_properties.tabColor='147765'
        sheet.row_dimensions[1].height=33
        for j,c in enumerate(sheet[1],1):
            c.fill=PatternFill('solid',fgColor='153C52')
            c.alignment=Alignment(wrap_text=True,vertical='center',indent=1)
            c.font=Font(name='Calibri',size=11,color='FFFFFF',bold=True)
        for i,row in enumerate(records,2):
            if isinstance(row,dict):
                if set(row)!=set(keys):raise ValueError('header mismatch on '+name+' '+str(set(keys)^set(row)))
                row=[row[k] for k in keys]
            if len(row)!=len(keys):raise ValueError('bad row width on '+name)
            if name in planned:
                # Capture before modifying the cells. A writer can truncate a string
                # or silently coerce a numeric-looking document name.
                planned[name][1].append(tuple(clean(value) for value in row))
            for j,value in enumerate(row,1):
                c=sheet.cell(i,j)
                c.value=clean(value)
                if isinstance(value,str):c.data_type='s'
                if isinstance(value,(Decimal,float)):
                    c.number_format=(formats or {}).get((name,keys[j-1]),'#,##0.0000')
                c.fill=PatternFill('solid',fgColor='EAF4F0' if i%2==0 else 'FFFFFF')
                c.font=Font(name='Calibri',size=11,color='0A6259' if j==1 else '183444',bold=j==1)
                c.alignment=Alignment(vertical='center',horizontal='left' if isinstance(value,str) else 'right',
                                      indent=1,wrap_text=True)
                c.border=Border(bottom=Side(style='hair',color='A6BEC0'))
        sheet.auto_filter.ref=sheet.dimensions
        widths=[]
        for j,key in enumerate(keys,1):
            width=max(14,min(54,max(len(str(c.value)) for c in sheet[get_column_letter(j)])+6))
            sheet.column_dimensions[get_column_letter(j)].width=width
            widths.append(width)
        for i in range(2,len(records)+2):
            depth=max(len(textwrap.wrap(str(c.value),max(8,int((width-4)*.85)))) for c,width in zip(sheet[i],widths))
            sheet.row_dimensions[i].height=min(350,max(22,16*depth+5))
    book.properties.creator='Proofline'
    book.properties.lastModifiedBy='Proofline'
    stream=io.BytesIO()
    book.save(stream)
    book.close()
    payload=stream.getvalue()
    if planned:
        import recordguard
        stored=openpyxl.load_workbook(bounded_package(payload),read_only=True,data_only=False,keep_links=False)
        try:
            for name,(header,expected) in planned.items():
                sheet=stored[name]
                if sheet.sheet_state!='visible':raise ValueError('hidden requirement register')
                def values():
                    for row in sheet.iter_rows():
                        if any(c.data_type in ('e','f') for c in row):
                            raise ValueError('formula or error in literal register')
                        yield tuple(c.value for c in row)
                recordguard.original_table(name,header,expected,values())
        finally:
            stored.close()
    return payload


def canvas(units,layers):
    d=ezdxf.new('R2010',units=units)
    d.header['$MEASUREMENT']=int(units not in (1,2))
    for k,color in layers.items():
        if k not in d.layers:d.layers.add(k,color=color,lineweight=18 if color==8 else 35)
    return d,d.modelspace()


def outline(m,layer,x0,y0,x1,y1,color=None):
    if x0>=x1 or y0>=y1:raise ValueError('invalid plan rectangle')
    attrs={'layer':layer}
    if color is not None:attrs['color']=color
    return m.add_lwpolyline([(x0,y0),(x1,y0),(x1,y1),(x0,y1)],close=True,dxfattribs=attrs)


def caption(m,layer,text,x,y,size,center=False):
    from ezdxf.enums import TextEntityAlignment
    elem=m.add_text(str(text),height=size,dxfattribs={'layer':layer})
    if center:elem.set_placement((x,y),align=TextEntityAlignment.MIDDLE_CENTER)
    else:elem.set_placement((x,y))
    return elem


def drawing(doc):
    from ezdxf import zoom
    zoom.extents(doc.modelspace(),factor=1.07)
    stream=io.StringIO()
    doc.write(stream)
    return stream.getvalue().encode('utf-8')
