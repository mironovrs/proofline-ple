"""Letter-size calculation pages with explicit units, measured columns and page boundaries."""
import io
import re
from reportlab.pdfgen.canvas import Canvas
from reportlab.lib.colors import HexColor
from reportlab.lib.utils import simpleSplit


NAVY='#132D48'
GREEN='#00776E'
PALE='#EAF3F2'
SLATE='#476478'
GOLD='#AD5529'


def ascii_text(s):
    return str(s).replace('×','x').replace('°',' deg').replace('–','-').replace('—','-').replace('’',"'").encode(
        'cp1252','replace').decode('cp1252')


class Pages:
    def __init__(self,title,mark,mode):
        self.title,self.mark,self.mode=title,mark,mode
        self.buf=io.BytesIO()
        self.c=Canvas(self.buf,pagesize=(612,792),invariant=True,pageCompression=1)
        self.c.setTitle(ascii_text(title))
        self.c.setAuthor('Engineering calculations')
        self.page=0
        self.y=0

    def text(self,x,y,s,size=10,color=NAVY,bold=False,right=False,limit=None):
        c=self.c
        c.setFillColor(HexColor(color))
        font='Helvetica-Bold' if bold else 'Helvetica'
        t=ascii_text(s)
        if limit and c.stringWidth(t,font,size)>limit:
            size=min(size,size*limit/c.stringWidth(t,font,size))
            if size<6.4:raise ValueError('column too narrow: '+t[:60])
        c.setFont(font,size)
        (c.drawRightString if right else c.drawString)(x,y,t)

    def rect(self,x,y,w,h,color):
        c=self.c
        c.setFillColor(HexColor(color))
        c.rect(x,y,w,h,fill=1,stroke=0)

    def page_start(self,heading,tag):
        if self.page:
            if self.y<38:raise ValueError('page overflow')
            self.c.showPage()
        self.page+=1
        self.rect(40,747,532,3,GREEN)
        self.text(40,726,self.mark,10,NAVY,True,limit=335)
        self.text(572,726,self.mode,10,GREEN,True,True,182)
        self.text(40,683,heading,24,NAVY,True,limit=530)
        self.text(40,661,tag,10,SLATE,limit=530)
        self.rect(40,50,532,.6,'#ABBDC6')
        self.text(40,32,'ENGINEERING REVIEW   /   '+self.title,8.5,SLATE,True,limit=415)
        self.text(572,32,f'SHEET   {self.page:02d}',8.5,GREEN,True,True)
        self.y=630

    def sub(self,t):
        self.text(40,self.y,t,13,GREEN,True,limit=530)
        self.y-=19

    def note(self,t):
        for line in simpleSplit(ascii_text(t),'Helvetica',10.2,527):
            self.text(40,self.y,line,10.2)
            self.y-=13.8
        self.y-=9

    def table(self,fields,rows,widths=None,numeric=None,h=20):
        widths=widths or [1]*len(fields)
        span=[532*v/sum(widths) for v in widths]
        if numeric is None:numeric=range(1,len(fields))
        for i,row in enumerate([fields,*rows]):
            if len(row)!=len(fields):raise ValueError('table width')
            if self.y-h<47:raise ValueError(f'page {self.page} table at {self.y}')
            self.rect(40,self.y-h+3,532,h,NAVY if not i else PALE if i%2 else '#F6F9FC')
            x=40
            for j,(s,d) in enumerate(zip(row,span)):
                self.text(x+d-6 if j in numeric else x+6,self.y-.5*h-.3,s,
                          8.6 if not i else 9.1,'#FFFFFF' if not i else NAVY,not i or not j,j in numeric,d-12)
                x+=d
            self.y-=h
        self.y-=15

    def close(self):
        if self.y<44:raise ValueError(f'overflow {self.y} on last page')
        self.c.save()
        return self.buf.getvalue()
