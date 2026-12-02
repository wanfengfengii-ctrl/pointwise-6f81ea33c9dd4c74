from tests.support import HttpCase


class OpeningTests(HttpCase):
    def test_open_fixed_show(self):
        revision = self.site.publish(first_beat=3, last_beat=4, default_preset=64, desks=['east', 'west'])
        opened = self.site.call('/open', {'revision_id': revision['revision_id'], 'request_id': 'opening'})
        played = self.site.advance(opened['show_id'], 3)
        self.scenario('v_open', {'first_beat': 3, 'last_beat': 4, 'default_preset': 64, 'desks': ['east', 'west']},
                      [revision['revision_id'], 3, ['east', 'west']],
                      [opened['revision_id'], opened['initial_beat'], opened['desks']],
                      [64, 64], [played['preset'], played['gain']],
                      ['program/revisions.py', 'program/sessions.py', 'speech/desks.py', 'mix/progression.py'],
                      '指定稿固定首拍和两席。开场空拍按该稿默认原设播放。')

    def test_reject_reversed_timeline(self):
        before = self.site.publish()
        error = self.site.call('/publish', {'program_id': 'lecture', 'source_id': 'hall',
                                           'first_beat': 9, 'last_beat': 2, 'limit': 20}, 400)
        after = self.site.publish()
        self.scenario('v_bad_timeline', {'first_beat': 9, 'last_beat': 2}, 'reversed_beat_range', error['error'],
                      1, after['revision_id'] - before['revision_id'],
                      ['program/timeline.py', 'program/validation.py', 'program/revisions.py'],
                      '首拍大于末拍时拒绝；其间无固定稿编号消耗。')

    def test_bad_publication_parameters_and_unknown_revision(self):
        body = {'program_id': 'lecture', 'source_id': 'hall', 'first_beat': 1, 'last_beat': 2, 'limit': 20}
        for changes in ({'first_beat': True}, {'last_beat': 1.5}, {'limit': 101},
                        {'default_preset': -1}, {'desks': ['A', 'A']}):
            with self.subTest(changes=changes):
                self.site.call('/publish', {**body, **changes}, 400)
        self.site.call('/open', {'revision_id': 99, 'request_id': 'absent'}, 404)

    def test_open_retries_same_registration_after_lost_reply(self):
        revision = self.site.publish()
        held = self.site.gate.hold('/internal/register', 'response')
        body = {'revision_id': revision['revision_id'], 'request_id': 'opening'}
        self.assertEqual(self.site.call('/open', body, 202), {'status': 'pending'})
        self.assertEqual(held.release(), [(200, {'status': 'registered'})])
        self.site.restart()
        opened = self.site.call('/open', body)
        self.assertEqual(opened['show_id'], 1)
        self.assertEqual(self.site.call('/open', body), opened)
        self.assertEqual(self.site.advance(opened['show_id'], 1)['gain'], 60)
