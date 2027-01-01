from unittest import TestCase
import spec_outline as so


class Outline(TestCase):
    def test_skip_rejected_subtree(self):
        items = [(1,'Discarded lead-in:'),(2,''),(3,'No ancestor.'),
                 (1,'Exchange.'),(2,'Checks:'),(3,'Ignore.'),(4,'Meter.'),
                 (3,''),(4,'Should not appear.'),(2,'Inspect.'),
                 (1,''),(2,'Orphan.'),(1,'Issue.')]
        kept = so.edited_list(items)
        self.assertEqual([x[1] for x in kept],['a. Exchange.','(1) Checks:','(a) Ignore.',
                                             '1. Meter.','(2) Inspect.','b. Issue.'])
        with self.assertRaises(ValueError):
            so.edited_list([(1,'Lead:'),(3,'Skip.')])

    def test_depth_and_numbering(self):
        base = [('part','PART 1   GENERAL'),('heading','1.1 REQUIREMENTS')]
        child = [('lower','1.1.1 Controls')]
        tail = [('part','PART 2   PRODUCTS'),('part','PART 3   EXECUTION')]
        nodes = [('text','Use clause '+str(i)) for i in range(4)]
        self.assertEqual(so.limited(nodes)[-1][1],'d. Use clause 3')
        so.check(base+child+so.limited(nodes)+tail)
        with self.assertRaises(ValueError):
            so.check(base+child+nodes+tail)
        for part in [[('lower','1.1.2 Design')],[('list2','(1) Install.')],
                     [('heading','1.2 Title')],[('lower','1.1.1.1 Deep')]]:
            with self.assertRaises(ValueError):
                so.check(base+part+tail)

    def test_standard_equality(self):
        self.assertFalse(so.referenced('REF 2','See REF 2.4 and REF 21.'))
        self.assertTrue(so.referenced('REF 2','Apply REF 2.'))
        self.assertEqual(so.heading('design for DC panels'),'Design For DC Panels')
        self.assertFalse(so.referenced('Q 12','Before Q 12-A'))
