"""A billing failure can be perfectly arithmetical and still buy the wrong enclosure."""
from collections import Counter
from decimal import Decimal
import unittest
from estimate import Product,assemble,allocations,price
from listings import check,permits,rows


def item(code,kind,features,label,rate=4):
    return Product(code,label,kind,frozenset(features.split()),'each',10,((1,Decimal(rate)),))


class Listings(unittest.TestCase):
    def setUp(self):
        self.catalogue={k.code:k for k in [
            item('gd','DEVICE','WET DAMP WEATHER-RESISTANT GFCI','protection'),
            item('wr','BOX','DRY','BOX, OUTLET, 4 IN SQUARE'),
            item('wp','BOX','DRY','CAST OUTLET BOX'),
            item('r','RING','DRY','RING'),
            item('m','BOX','MASONRY','MASONRY BOX'),
            item('fa','APPLIANCE','FIRE-ALARM MANUAL-STATION','STATION'),
            item('wrong','COVER','WET','WHILE-IN-USE NON-LOCKING COVER')]}
        self.marks={m:dict(DESCRIPTION=desc,MOUNTING='WALL') for m,desc in [
            ('X','RECEPTACLE, DUPLEX'),('Y','RECEPTACLE, DUPLEX, WEATHER-RESISTANT'),
            ('S','STATION, MANUAL')]}
        self.pairs={('X','DAMP'):3,('Y','DRY-STUD'):2,('S','DRY-MASONRY'):1}

    def test_incomplete_listing(self):
        held=Counter()
        parts,_=assemble(self.marks,self.pairs,self.catalogue,held)
        self.assertEqual(parts,{(('X','DAMP'),'gd'):3,(('Y','DRY-STUD'),'gd'):2,
                                (('S','DRY-MASONRY'),'fa'):1,(('S','DRY-MASONRY'),'m'):1})
        self.assertEqual(sum(held.values()),15)
        self.assertEqual(len(held),6)
        note='\n'.join(rows(held))
        check(self.marks,self.pairs,self.catalogue,parts,held,note)
        with self.assertRaises(ValueError):check(self.marks,self.pairs,self.catalogue,parts,held,'')
        parts[('X','DAMP'),'wp']=3
        with self.assertRaises(ValueError):check(self.marks,self.pairs,self.catalogue,parts,held,note)

    def test_partial_words_and_denials(self):
        for text in ['PRECAST','NON-CAST','WITHOUT CAST','CAST NOT RATED FOR WET']:
            self.assertFalse(permits(item('u','BOX','WET',text+' OUTLET'), 'wet_box'))
        self.assertTrue(permits(item('u','BOX','WET','DIE-CAST OUTLET'), 'wet_box'))
        for text in ['NON-LOCKABLE','NOT LOCKABLE','UNLOCKABLE','NO LOCKING LOCKABLE']:
            hood='HINGED GASKETED EXTRA-DUTY WHILE-IN-USE WEATHER-RESISTANT '+text
            self.assertFalse(permits(item('u','HOOD','WET',hood),'hood'))
        self.assertFalse(permits(item('u','PLATE','WET','GASKETLESS PLATE'),'plate'))

    def test_discount_assumptions(self):
        for schedule in [(),((2,Decimal(3)),),((1,Decimal(2)),(10,Decimal(4))),
                         ((1,Decimal('3.141')),),((1,Decimal(8)),(1,Decimal(5)))]:
            p=Product('u','widget','BOX',frozenset(['DRY']),'each',8,schedule)
            with self.assertRaises(ValueError):allocations([(('r','s'),5,['u'])],{'u':p})

    def test_complete_offer(self):
        for p in [item('wb','BOX','WET','CAST OUTLET BOX'),
                  item('pp','PLATE','WET','GASKETED PLATE'),
                  item('hh','HOOD','WET','HINGED LOCKABLE WHILE-IN-USE EXTRA-DUTY WEATHER-RESISTANT GASKETED')]:
            self.catalogue[p.code]=p
        held=Counter()
        parts,_=assemble(self.marks,self.pairs,self.catalogue,held)
        self.assertFalse(held)
        check(self.marks,self.pairs,self.catalogue,parts,held,'')
        bill,net,total=price(parts,self.catalogue,5)
        self.assertEqual(net['hh'],5)
        self.assertEqual(total,22*4)
        self.assertTrue(all(x['quantity']==10 for x in bill if x['condition']=='(STOCK)'))

    def test_overlapping_substitutions(self):
        products={k:item(k,'BOX','DRY','A',v) for k,v in [('B',4),('C',5)]}
        products['A']=Product('A','A','BOX',frozenset(['DRY']),'each',12,((1,Decimal(6)),(10,Decimal(3))))
        needs=[(('p','x'),6,['A','B']),(('q','y'),4,['A','C'])]
        result=allocations(needs,products)
        self.assertEqual(result,{(('p','x'),'A'):6,(('q','y'),'A'):4})
        bill,net,total=price(result,products,5)
        self.assertEqual(total,30)
        self.assertEqual(bill[-1]['quantity'],12)
        self.assertEqual(net['A'],10)
