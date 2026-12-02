from tests.support import HttpCase


class SpeechTests(HttpCase):
    def test_delayed_delivery_after_end(self):
        show = self.site.show(first_beat=4, last_beat=4, default_preset=45)
        held = self.site.gate.hold('/internal/action', 'request', request_id='B4')
        self.site.act(show, 'B', 4, 'B4', status=202)
        pending = self.site.advance(show, 4, 'bg4', 202)
        self.assertNotIn('receipt_id', pending)
        self.site.act(show, 'B', 4, 'B-end', 'end')
        played = self.site.advance(show, 4, 'bg4')
        [(status, delivered)] = held.release()
        self.assertEqual(status, 200)
        old = self.site.act(show, 'B', 4, 'B4')
        self.assertEqual(old, self.site.receipt(show, 'speech', 'B4'))
        self.site.act(show, 'B', 4, 'B4', action='end', status=409)
        after = self.site.receipt(show, 'background', 'bg4')
        book = self.site.book(self.site.seal(show)['book_id'])
        self.scenario('v_ended', {'beat': 4, 'sequence': ['hold B4', 'end B', 'release B4']},
                      ['not_sent', 'ended'], [delivered['outcome'], old['reason']],
                      [45, True, 'B-end'], [after['gain'], played == after, book['beats'][0]['speech'][1]['request_id']],
                      ['speech/endings.py', 'speech/delivery.py', 'speech/receipts.py', 'mix/output.py'],
                      '结束先于原请求抵达，乙的晚到送入不改变拍 4 的静音及背景首执。')

    def test_first_delivery_after_idle_cutoff_is_unsent(self):
        show = self.site.show(last_beat=1)
        played = self.site.advance(show, 1)
        late = self.site.act(show, 'A', 1, 'late')
        self.assertEqual((late['outcome'], late['reason']), ('not_sent', 'beat_closed'))
        self.assertEqual(self.site.advance(show, 1), played)
        book = self.site.book(self.site.seal(show)['book_id'])
        self.assertEqual(book['beats'][0]['speech'][0],
                         {'desk': 'A', 'outcome': 'silent', 'source': 'idle', 'request_id': None})
