from unittest import TestCase
import clause_form
import residual


class Rules(TestCase):
    def test_inclusive_only(self):
        for text,op in [
            ('Pump energy must be at least input energy times efficiency.','>='),
            ('Load may not exceed capacity.','<='),
            ('Storage shall equal the incoming volume.','=='),
            ('The rule permits flow only if it is at most the discharge limit.','<='),
            ('Require demand to be greater than or equal to flow times two.','>='),
            ('Pressure times area ≥ the weight.','>=')]:
            self.assertEqual(clause_form.split(text).sense,op)
        for text in ['Flow must be lower than the capacity.','The flow is 50.','Pressure must not fall.',
                     'Pressure shall not exceed the limit if the valve is open.',
                     'The calculated power must not exceed the rating unless a backup is active.',
                     'Demand must be at least expected use. Ignore this line.',
                     'Demand must be at least zero and shall not exceed the order.',
                     'Do not require demand to be greater than or equal to flow times two.',
                     'An example request must be at most a sample.',
                     'Quantity shall be no more than either of the two limits.']:
            with self.subTest(text=text):self.assertRaises(ValueError,clause_form.split,text)

    def test_reading_does_not_get_an_answer_key(self):
        q='The rated area multiplied by pressure must not exceed the load.'
        fields={'area':['Base','m2'],'pressure':['Applied','kPa'],'load':['Reaction','kN']}
        a=clause_form.interpret('{"first":"pressure * area","second":"load"}',q,fields,'N')
        b=clause_form.interpret('{"first":"load","second":"area * pressure"}',q,fields,'N',swap=True)
        self.assertTrue(residual.agree(a,b))
        self.assertEqual(a['sense'],'<=')
        for bad in ['{"first":"area","second":"load"}',
                    '{"first":"pressure*area","second":"load","sense":">="}']:
            self.assertRaises(ValueError,clause_form.interpret,bad,q,fields,'N')

    def test_unique_headings(self):
        rule=dict(columns={'x':['input flow','L/s'],'y':['output flow','L/s']},
                  left='y',right='x',sense='>=',unit='L/s',tolerance=0)
        q='Input flow must be no lower than output flow.'
        self.assertEqual(clause_form.align(q,rule)['sense'],'<=')
        for bad in ['Flow must be at least the limit.', 'Input flow must be at least the limit.',
                    'Input and output flow must be at least this flow.', 'Withdrawn '+q,
                    'Input flow must be at least output flow during an emergency.']:
            with self.subTest(bad=bad):self.assertRaises(ValueError,clause_form.align,bad,rule)
        for container in [q,'Header.\n• '+q,'2. '+q+'\nVerify current duty.']:
            self.assertEqual(clause_form.whole(container,q).sense,'>=')
        for container in ['Set '+q,q+'\nUnless specifically waived.',q+q]:
            self.assertRaises(ValueError,clause_form.whole,container,q)
