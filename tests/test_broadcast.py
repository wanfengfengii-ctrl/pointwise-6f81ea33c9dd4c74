from tests.support import HttpCase, overlap


class BroadcastTests(HttpCase):
    def test_one_desk_and_restore(self):
        show = self.site.show(last_beat=3)
        first = self.site.advance(show, 1, 'bg1')
        self.site.act(show, 'A', 2, 'A2')
        second = self.site.advance(show, 2, 'bg2')
        self.site.act(show, 'A', 3, 'A-end', 'end')
        third = self.site.advance(show, 3, 'bg3')
        self.scenario('v_solo', {'A': [2], 'end': 3, 'preset': 60, 'limit': 20},
                      [60, 20, 60], [first['gain'], second['gain'], third['gain']],
                      60, self.site.receipt(show, 'background', 'bg3')['gain'],
                      ['speech/endings.py', 'mix/gain.py', 'mix/progression.py', 'mix/output.py'],
                      '仅第二拍有实际口述，因此只有第二拍限幅。')

    def test_overlap_with_live_fader(self):
        show = self.site.show()
        results = overlap(self.site, show)
        book = self.site.book(self.site.seal(show)['book_id'])
        sources = [[fact['request_id'] for fact in row['speech'] if fact['outcome'] == 'sent'] for row in book['beats']]
        self.scenario('v_overlap', {'A': [2, 3], 'B': [3, 4], 'gain_change': [4, 45]},
                      [60, 20, 20, 20, 45], [row['gain'] for row in results],
                      [[], ['A2'], ['A3', 'B3'], ['B4'], []], sources,
                      ['speech/delivery.py', 'background/schedule.py', 'mix/progression.py', 'review/provenance.py'],
                      '拍 4 仍有乙实送。拍 5 空拍恢复到 45，实际口述出处按拍记。')

    def test_refuse_retroactive_gain(self):
        show = self.site.show(first_beat=2, last_beat=2)
        self.site.act(show, 'A', 2, 'A2')
        before = self.site.advance(show, 2, 'bg2')
        error = self.site.gain(show, 2, 15, 'late', 409)
        after = self.site.receipt(show, 'background', 'bg2')
        self.scenario('v_retroactive_gain', {'played_beat': 2, 'attempted_preset': 15},
                      'beat_already_played', error['error'], [60, 20, True],
                      [after['preset'], after['gain'], before == after],
                      ['background/fader.py', 'mix/output.py', 'mix/receipts.py'],
                      '拍 2 实播后拒绝对该拍新调档，原执保持 60 和 20。')

    def test_confirmed_desk_is_enough(self):
        show = self.site.show(last_beat=1)
        self.site.act(show, 'A', 1, 'A1')
        held = self.site.gate.hold('/internal/action', 'request', request_id='B1')
        self.site.act(show, 'B', 1, 'B1', status=202)
        self.assertEqual(self.site.receipt(show, 'speech', 'B1', 202)['status'], 'pending')
        played = self.site.advance(show, 1, 'bg')
        self.assertEqual(played['gain'], 20)
        self.assertEqual(self.site.seal(show, status=202)['missing'], ['1:speech:B'])
        self.assertEqual(held.release()[0][1]['outcome'], 'sent')
        self.assertEqual(self.site.advance(show, 1, 'bg'), played)
        book = self.site.book(self.site.seal(show)['book_id'])
        self.assertEqual([fact['request_id'] for fact in book['beats'][0]['speech']], ['A1', 'B1'])

    def test_gain_replay_and_advance_aliases(self):
        show = self.site.show(last_beat=2)
        first = self.site.gain(show, 1, 45, 'first')
        self.site.gain(show, 1, 52, 'second')
        self.assertEqual(self.site.gain(show, 1, 45, 'first'), first)
        self.site.gain(show, 1, 46, 'first', 409)
        played = self.site.advance(show, 1, 'bg')
        self.assertEqual((played['preset'], played['preset_request_id']), (52, 'second'))
        self.assertEqual(self.site.gain(show, 1, 45, 'first'), first)
        self.assertEqual(self.site.advance(show, 1, 'alias'), played)
        self.assertEqual(self.site.receipt(show, 'background', 'alias'), played)
        self.site.advance(show, 2, 'alias', 409)
        self.site.advance(show, 3, 'beyond', 400)
