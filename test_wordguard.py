from dataclasses import dataclass
from types import SimpleNamespace as NS
from unittest import TestCase
import evidence
import wordguard


@dataclass
class Grid:
    columns:list
    rows:list


class Message(TestCase):
    def setUp(self):
        self.memo=NS(title='Chiller order',subject='Hold',decision='Pending',authority='Specification',
                     purpose='Scope',sections=[('Item',[Grid(['id','A','V'],[['a',2,3],['b',5,4]])]),
                       ('Remark',['Read [R2]','Verify','Verify'])])
        self.src=['[R2]   name.csv']
        self.wanted=list(wordguard.ordered(self.memo,Grid,self.src))

    def test_loss(self):
        wordguard.require(self.wanted,self.wanted,['R2'])
        t=self.wanted[3]
        self.assertEqual(t[0],'grid')
        changed=wordguard.table([['id','V','A'],['a',2,3],['b',5,4]])
        for mutation in [self.wanted[:3]+[changed]+self.wanted[4:],self.wanted[:4]+[t]+self.wanted[4:],
                         self.wanted[:6]+self.wanted[7:],self.wanted[:-1]+[('text','[R2] other')],
                         self.wanted[:2]+self.wanted[4:6]+self.wanted[2:4]+self.wanted[6:]]:
            with self.assertRaises(ValueError):wordguard.require(self.wanted,mutation,['R2'])
        with self.assertRaises(ValueError):wordguard.require(self.wanted,self.wanted,['R1'])
        with self.assertRaises(ValueError):wordguard.require(self.wanted,self.wanted,['R2','R2'])

    def test_numbered(self):
        issued=list(wordguard.ordered(self.memo,Grid,self.src,True))
        self.assertEqual([x[1] for x in issued[:4]],['Chiller order','Scope','[R2] name.csv','Specification'])
        self.assertEqual(issued[-1],('text','Pending'))
        wordguard.require(issued,[('text','Template title'),*issued],['R2'])

    def test_namespace(self):
        index=evidence.Index()
        index.insert('fresh.txt',[('p1','See [R1] in the older record.')])
        index.insert('old.pdf',[('p2','Test pressure')])
        index.insert('observation.md',[('p1','Test 134')])
        issued={'old.pdf':'R1','other.bin':'R3'}
        result=index.aligned(issued)
        self.assertEqual(result.titles,{'R2':'fresh.txt','R1':'old.pdf','R4':'observation.md'})
        excerpt=result.search('fresh',refs={'R2'})
        self.assertEqual(evidence.codes(excerpt),{'R2'})
        self.assertFalse(evidence.register_citations('[R4] and [R2]',excerpt,issued,result))
        self.assertEqual(len(issued),2)
        self.assertTrue(evidence.register_citations('[R2] check',excerpt,issued,result))
        self.assertEqual(issued['fresh.txt'],'R2')
        result.titles['R2']='replacement.txt'
        self.assertFalse(evidence.register_citations('[R2] check',excerpt,issued,result))
        self.assertEqual(index.titles['R1'],'fresh.txt')

    def test_duplicate_titles(self):
        idx=evidence.Index()
        idx.insert('x',[('p2','First')])
        idx.insert('x',[('p3','Second')])
        with self.assertRaises(ValueError):idx.aligned({'name':'R1','two':'R1'})
        self.assertFalse(idx.aligned({'x':'R3'}).items)
