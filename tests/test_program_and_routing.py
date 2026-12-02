from tests.support import HttpCase, overlap


class ProgramAndRoutingTests(HttpCase):
    def test_fixed_revision_selection(self):
        old = self.site.publish(first_beat=2, last_beat=3, default_preset=60, desks=['east', 'west'])
        new = self.site.publish(first_beat=5, last_beat=6, default_preset=37)
        self.assertNotEqual(old['revision_id'], new['revision_id'])
        body = {'revision_id': old['revision_id'], 'request_id': 'open-old'}
        session = self.site.call('/open', body)
        replay = self.site.call('/open', body)
        self.site.call('/open', {**body, 'revision_id': new['revision_id']}, 409)
        show = session['show_id']
        at_two = self.site.advance(show, 2)
        west = self.site.act(show, 'west', 3, 'west3')
        self.site.act(show, 'A', 3, 'wrong-desk', status=404)
        self.scenario('v_open.fixed_revision_selection', {'old_first': 2, 'new_first': 5, 'requested': old['revision_id']},
                      [old['revision_id'], 2, True], [session['revision_id'], session['initial_beat'], session == replay],
                      [60, 'sent', 'west'], [at_two['preset'], west['outcome'], west['desk']],
                      ['program/revisions.py', 'program/sessions.py', 'background/schedule.py', 'speech/desks.py'],
                      '两次定版独立，指定旧稿令两席与背景继续沿用旧参数。')

    def test_seed_resume(self):
        initial = self.site.call('/examples/seed', {'example_ids': ['lecture']})['examples'][0]
        self.site.gain(initial['show_id'], 1, 45, 'live')
        expanded = self.site.call('/examples/seed', {})
        self.site.restart()
        again = self.site.call('/examples/seed', {})
        played = self.site.advance(initial['show_id'], 1)
        self.scenario('v_open.seed_resume', {'first_seed': ['lecture'], 'live_preset': 45, 'second_seed': 'all'},
                      [['lecture', 'reading'], True, True],
                      [[row['example_id'] for row in expanded['examples']], initial == expanded['examples'][0], expanded == again],
                      [45, 45, 'live'], [played['preset'], played['gain'], played['preset_request_id']],
                      ['program/bootstrap.py', 'program/sessions.py', 'background/schedule.py', 'background/fader.py'],
                      '补建阅读样例，原讲座场次和首拍调档保持固定。')

    def test_effective_order(self):
        show = self.site.show()
        results = overlap(self.site, show, ordered_faders=True)
        book = self.site.book(self.site.seal(show)['book_id'])
        self.scenario('v_overlap.effective_order', {'faders_in_arrival_order': [[5, 45], [3, 55]]},
                      [[60, 60, 55, 55, 45], [60, 20, 20, 20, 45]],
                      [[row['preset'] for row in results], [row['gain'] for row in results]],
                      [None, None, 'gain3', 'gain3', 'gain5'], [row['preset_request_id'] for row in book['beats']],
                      ['background/schedule.py', 'background/inputs.py', 'mix/progression.py', 'review/provenance.py'],
                      '在适用记录中先比较生效拍。拍 5 的 45 不被更晚提交的拍 3 调档覆盖。')

    def test_type_scoped_receipt(self):
        show = self.site.show(last_beat=1)
        delivered = self.site.act(show, 'A', 1, 'speech-A')
        played = self.site.advance(show, 1, 'bg-1')
        wrong_speech = self.site.receipt(show, 'speech', 'bg-1', 404)
        wrong_background = self.site.receipt(show, 'background', 'speech-A', 404)
        speech = self.site.receipt(show, 'speech', 'speech-A')
        background = self.site.receipt(show, 'background', 'bg-1')
        book = self.site.book(self.site.seal(show)['book_id'])
        self.scenario('v_solo.type_scoped_receipt', {'speech_number': 'speech-A', 'background_number': 'bg-1'},
                      ['unknown_receipt', 'unknown_receipt', True, True],
                      [wrong_speech['error'], wrong_background['error'], speech == delivered, background == played],
                      [1, ['speech-A']], [len(book['beats']), [fact['request_id'] for fact in book['beats'][0]['speech']
                                                           if fact['outcome'] == 'sent']],
                      ['mix/receipts.py', 'mix/output.py', 'speech/receipts.py', 'review/completeness.py'],
                      '交换类型查阅均拒绝，签发时仍只有一个背景拍和一条实际送入。')
