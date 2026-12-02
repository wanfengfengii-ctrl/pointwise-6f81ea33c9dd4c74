from tests.support import HttpCase, overlap
from tests.test_closure import hold_speech_evidence


class JointEvidenceTests(HttpCase):
    def test_unresolved_gain(self):
        show = self.site.show(last_beat=1)
        held = self.site.gate.hold('/internal/action', 'request', request_id='A1')
        self.site.act(show, 'A', 1, 'A1', status=202)
        before = self.site.advance(show, 1, 'bg1', 202)
        queried = self.site.receipt(show, 'background', 'bg1', 202)
        self.assertEqual(held.release()[0][1]['outcome'], 'sent')
        after = self.site.advance(show, 1, 'bg1')
        self.scenario('v_solo.unresolved_gain', {'preset': 60, 'limit': 20, 'A1': 'request held'},
                      ['pending', False, 'pending'], [before['status'], 'receipt_id' in before, queried['status']],
                      [20, 'bg1'], [after['gain'], after['receipt_id']],
                      ['speech/delivery.py', 'mix/receipts.py', 'mix/gain.py', 'mix/progression.py'],
                      '原设 60 与限幅 20 不同，A1 在途时无成功首执，实送成立后才播 20。')

    def test_committed_before_end(self):
        show = self.site.show(first_beat=3, last_beat=4, default_preset=45)
        held = self.site.gate.hold('/internal/action', 'response', request_id='B3')
        self.site.act(show, 'B', 3, 'B3', status=202)
        concealed = self.site.gate.hold('/internal/beat', 'response', desk='B', beat=3)
        self.site.act(show, 'B', 3, 'B-end', 'end')
        self.site.advance(show, 3, 'bg3', 202)
        [(status, first)] = held.release()
        self.assertEqual(status, 200)
        self.assertEqual(len(concealed.release()), 1)
        self.site.restart()
        queried = self.site.receipt(show, 'speech', 'B3')
        replay = self.site.act(show, 'B', 3, 'B3')
        self.site.act(show, 'B', 3, 'other')
        limited = self.site.advance(show, 3, 'bg3')
        quiet = self.site.advance(show, 4, 'bg4')
        book = self.site.book(self.site.seal(show)['book_id'])
        self.scenario('v_ended.committed_before_end', {'sequence': ['B3 commits', 'reply held', 'end B', 'restart']},
                      ['sent', True, True], [queried['outcome'], queried == replay,
                                             {key: queried[key] for key in first} == first],
                      [20, 45, 'B3'], [limited['gain'], quiet['gain'], book['beats'][0]['speech'][1]['request_id']],
                      ['speech/delivery.py', 'speech/endings.py', 'speech/receipts.py', 'mix/progression.py'],
                      '拍 3 先实送，结束不覆盖原执，拍 4 确定静音。')

    def test_complete_then_seal(self):
        show = self.site.show(last_beat=1, default_preset=15)
        action, beat, original = hold_speech_evidence(self.site, show)
        before = self.site.advance(show, 1, 'bg1')
        first_seal = self.site.seal(show, status=202)
        action.release()
        beat.release()
        self.assertEqual(self.site.seal(show, status=202)['missing'], ['1:original:B'])
        original.release()
        final = self.site.seal(show)
        book = self.site.book(final['book_id'])
        after = self.site.receipt(show, 'background', 'bg1')
        self.scenario('v_pending_book.complete_then_seal', {'preset': 15, 'same_seal_request': True, 'B1': 'reply held'},
                      ['pending', 'sealed', True], [first_seal['status'], final['status'], before == after],
                      [15, 'B1', 'seal-lecture'],
                      [book['beats'][0]['gain'], book['beats'][0]['speech'][1]['request_id'], book['seal_request_id']],
                      ['review/completeness.py', 'review/provenance.py', 'review/books.py', 'mix/output.py'],
                      '补齐乙证据可续签原申请，背景原执和档位仍保持 15。')

    def test_beat_provenance(self):
        show = self.site.show(last_beat=2)
        for beat in (1, 2):
            self.site.act(show, 'A', beat, f'original-{beat}')
            self.site.advance(show, beat)
        sealed = self.site.seal(show)
        self.site.restart()
        book = self.site.book(sealed['book_id'])
        sources = [[row['beat'], row['speech'][0]['request_id']] for row in book['beats']]
        receipts = [self.site.receipt(show, 'speech', request_id)['beat'] for _, request_id in sources]
        self.scenario('v_read.beat_provenance', {'A': [[1, 'original-1'], [2, 'original-2']]},
                      [[1, 'original-1'], [2, 'original-2']], sources, [1, 2], receipts,
                      ['speech/delivery.py', 'review/provenance.py', 'review/seal.py', 'review/readback.py'],
                      '相邻拍用各自的实送原号，原号查回的拍也必须对应。')

    def test_snapshot_gain(self):
        show = self.site.show()
        overlap(self.site, show)
        sealed = self.site.seal(show)
        before = self.site.book(sealed['book_id'])
        self.site.restart()
        after = self.site.book(sealed['book_id'])
        background = self.site.receipt(show, 'background', 'bg5')
        self.scenario('v_read.snapshot_gain', {'fixed_default': 60, 'gain_change': [4, 45], 'quiet_beat': 5},
                      [45, 45, 45, True],
                      [before['beats'][-1]['gain'], after['beats'][-1]['gain'], background['gain'], before == after],
                      'gain4', after['beats'][-1]['preset_request_id'],
                      ['background/schedule.py', 'mix/output.py', 'review/books.py', 'review/readback.py'],
                      '静音拍恢复到 45，签发、重读及背景原执三个读取结果一致。')
