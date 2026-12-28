import unittest, json, copy
import review as r
class Tests(unittest.TestCase):
    bank=json.loads((r.P/'bank.json').read_text('utf8'))
    def test_bank(self):
        self.assertEqual(len(self.bank),348)
        for q in self.bank:
            self.assertFalse(q['published'])
            self.assertEqual(q['review'],'PENDING')
            r.check(q)
    def test_no_hint(self):
        for q in self.bank:
            self.assertEqual(set(r.blind(q)),{'grade','subject','prompt','choices'})
    def test_bad_key(self):
        for q in self.bank:
            if not q['template']:continue
            x=copy.deepcopy(q)
            x['answer']=str((int(q['answer'])+1)%4)
            with self.assertRaises(ValueError):r.check(x)
    def test_bad_choices(self):
        x=copy.deepcopy(self.bank[0])
        x['choices'][0]['text']=x['choices'][1]['text']
        with self.assertRaises(ValueError):r.check(x)
    def test_review(self):
        for q in self.bank:
            a=dict(optionId=q['answer'],unique=True,suitable=True,explanation='test')
            self.assertTrue(r.verdict(q,a).startswith('MATCH_PENDING'))
            for bad in [None,{},dict(a,unique=False),dict(a,suitable=False),dict(a,optionId='X'),dict(a,explanation='')]:
                self.assertEqual(r.verdict(q,bad),'QUARANTINED')

