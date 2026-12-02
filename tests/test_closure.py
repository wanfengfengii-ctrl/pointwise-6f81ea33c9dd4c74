from tests.support import HttpCase, overlap


def hold_speech_evidence(site, show):
    action = site.gate.hold('/internal/action', 'response', request_id='B1')
    beat = site.gate.hold('/internal/beat', 'response', desk='B', beat=1)
    original = site.gate.hold('/internal/receipt', 'response', request_id='B1')
    site.act(show, 'B', 1, 'B1', status=202)
    return action, beat, original


class ClosureTests(HttpCase):
    def test_book_waits_after_invariant_gain(self):
        show = self.site.show(last_beat=1, default_preset=15)
        hold_speech_evidence(self.site, show)
        background = self.site.advance(show, 1, 'bg1')
        listed = self.site.receipt(show, 'background', 'bg1')
        speech = self.site.receipt(show, 'speech', 'B1', 202)
        seal = self.site.seal(show, status=202)
        self.scenario('v_pending_book', {'preset': 15, 'limit': 20, 'withheld': ['B1', 'B beat', 'B1 lookup']},
                      [15, True, 'pending'], [background['gain'], background == listed, speech['status']],
                      ['pending', ['1:speech:B'], False], [seal['status'], seal['missing'], 'book_id' in seal],
                      ['mix/gain.py', 'mix/receipts.py', 'review/completeness.py', 'review/seal.py'],
                      '原设 15 无论乙是否实送都不变，场册仍须等乙事实。')

    def test_read_fixed_book_after_restart(self):
        show = self.site.show()
        overlap(self.site, show)
        sealed = self.site.seal(show)
        before = self.site.book(sealed['book_id'])
        self.site.restart()
        after = self.site.book(sealed['book_id'])
        replay = self.site.seal(show)
        self.scenario('v_read', {'show_id': show, 'book_id': sealed['book_id'], 'restart': True},
                      True, before == after, [[60, 20, 20, 20, 45], sealed['book_id']],
                      [[row['gain'] for row in after['beats']], replay['book_id']],
                      ['review/seal.py', 'review/books.py', 'review/readback.py'],
                      '签发的拍序与各档位原样回读。同请求复领取相同场册号。')

    def test_missing_beats_hold_seal_and_wrong_book_is_unknown(self):
        show = self.site.show(last_beat=2)
        self.site.advance(show, 2)
        self.assertEqual(self.site.seal(show, status=202)['missing'], ['1:background'])
        self.site.book(999, 404)
        self.site.advance(show, 1)
        first = self.site.seal(show)
        self.assertEqual(self.site.seal(show, 'second-seal'), first)
        another = self.site.show(last_beat=1)
        self.site.seal(another, 'second-seal', status=409)
