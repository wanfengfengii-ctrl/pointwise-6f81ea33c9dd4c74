"""双拍静音基准（QUIET_PAIR.md）的端到端回归。

这些用例按文档“两拍例子”与开场/封册契约复演真实 HTTP 服务与扣包闸门，
同时覆盖重开复领、同号同参续办与普通场次不变形。
"""
from tests.support import HttpCase


def hold_evidence(site, request_id, desk, beat):
    """扣住一笔送入的实送回包、拍观察与原执查询，使证据暂时不可得。"""
    action = site.gate.hold('/internal/action', 'response', request_id=request_id)
    beat_view = site.gate.hold('/internal/beat', 'response', desk=desk, beat=beat)
    original = site.gate.hold('/internal/receipt', 'response', request_id=request_id)
    return action, beat_view, original


def open_quiet(site, **overrides):
    publication = dict(program_id='lecture', source_id='hall', first_beat=1,
                       last_beat=2, limit=20, default_preset=60)
    publication.update(overrides.pop('publication', {}))
    quiet_pair = overrides.pop('quiet_pair', {'first_beat': 1, 'reference_preset': 60})
    revision = site.publish(**publication)
    body = {'revision_id': revision['revision_id'], 'request_id': f"open-{revision['revision_id']}"}
    if quiet_pair is not None:
        body['quiet_pair'] = quiet_pair
    opened = site.call('/open', body)
    return opened['show_id'], body, opened, revision


class QuietOpeningTests(HttpCase):
    def test_open_requires_pair_inside_range_and_matching_reference(self):
        # 参考档与开场原设不一致 → 400，且没有消耗开场号/场次。
        rev = self.site.publish(first_beat=1, last_beat=2, default_preset=60, limit=20)
        body = {'revision_id': rev['revision_id'], 'request_id': 'bad-ref',
                'quiet_pair': {'first_beat': 1, 'reference_preset': 45}}
        self.site.call('/open', body, 400)

        # 第二拍超出拍界（对拍界 1..2 指定 first_beat=2）。
        self.site.call('/open', {'revision_id': rev['revision_id'], 'request_id': 'bad-range',
                                 'quiet_pair': {'first_beat': 2, 'reference_preset': 60}}, 400)
        # first_beat 本身越界。
        self.site.call('/open', {'revision_id': rev['revision_id'], 'request_id': 'bad-first',
                                 'quiet_pair': {'first_beat': 3, 'reference_preset': 60}}, 400)
        # 档位非法 / 参数形状错误。
        for qp in ({'first_beat': 1, 'reference_preset': 101},
                   {'first_beat': 1, 'reference_preset': -1},
                   {'first_beat': True, 'reference_preset': 60},
                   {'first_beat': 1},
                   {'reference_preset': 60},
                   [],
                   60):
            with self.subTest(qp=qp):
                self.site.call('/open', {'revision_id': rev['revision_id'],
                                        'request_id': f'bad-param-{str(qp)[:8]}',
                                        'quiet_pair': qp}, 400)
        # 合法开场成功，且同号同参复领一致。
        ok_body = {'revision_id': rev['revision_id'], 'request_id': 'good-open',
                   'quiet_pair': {'first_beat': 1, 'reference_preset': 60}}
        opened = self.site.call('/open', ok_body)
        self.assertEqual(opened['show_id'], 1)
        self.assertEqual(self.site.call('/open', ok_body), opened)

    def test_open_binding_rejects_parameter_changes(self):
        show, body, opened, _ = open_quiet(
            self.site, publication=dict(first_beat=1, last_beat=3, default_preset=60, limit=20),
            quiet_pair={'first_beat': 1, 'reference_preset': 60})
        self.assertEqual(show, opened['show_id'])
        # 改参考档 / 改首拍（新对仍在拍界内）/ 省略保护，均为已绑定开场号改参 → 409。
        self.site.call('/open', {**body, 'quiet_pair': {'first_beat': 1, 'reference_preset': 61}}, 409)
        self.site.call('/open', {**body, 'quiet_pair': {'first_beat': 2, 'reference_preset': 60}}, 409)
        self.site.call('/open', {'revision_id': body['revision_id'], 'request_id': body['request_id']}, 409)
        # 同号同参仍可复领。
        self.assertEqual(self.site.call('/open', body), opened)

    def test_custom_pair_inside_wider_timeline(self):
        show, _, opened, _ = open_quiet(
            self.site, publication=dict(first_beat=3, last_beat=5, default_preset=60, limit=20),
            quiet_pair={'first_beat': 4, 'reference_preset': 60})
        self.assertEqual(opened['initial_beat'], 3)
        # 保护对为 4、5；拍 3 不在对内，照常推进。
        played3 = self.site.advance(show, 3, 'bg3')
        self.assertEqual((played3['beat'], played3['preset'], played3['gain']), (3, 60, 60))

    def test_ordinary_open_has_no_quiet_reference_field(self):
        show = self.site.show(last_beat=1)
        self.site.advance(show, 1, 'bg1')
        book = self.site.book(self.site.seal(show)['book_id'])
        self.assertNotIn('quiet_reference', book)

    def test_protected_open_retries_after_lost_registration_reply(self):
        revision = self.site.publish(first_beat=1, last_beat=2, default_preset=60, limit=20)
        body = {'revision_id': revision['revision_id'], 'request_id': 'open-qp-retry',
                'quiet_pair': {'first_beat': 1, 'reference_preset': 60}}
        held = self.site.gate.hold('/internal/register', 'response')
        self.assertEqual(self.site.call('/open', body, 202), {'status': 'pending'})
        self.assertEqual(held.release(), [(200, {'status': 'registered'})])
        self.site.restart()
        opened = self.site.call('/open', body)
        self.assertEqual(opened['show_id'], 1)
        self.assertEqual(self.site.advance(opened['show_id'], 1, 'bg1')['gain'], 60)
        self.assertEqual(self.site.advance(opened['show_id'], 2, 'bg2')['gain'], 60)
        book = self.site.book(self.site.seal(opened['show_id'])['book_id'])
        self.assertEqual(book['quiet_reference']['beat'], 1)


class QuietPairExampleTests(HttpCase):
    def test_worked_example_lost_answer_then_tune_and_continue(self):
        """QUIET_PAIR 两拍例子第一段：G@45 因 S 失答返 202；H@60 受理；
        证据恢复后原参续办 G 返 409；实播 20/60；场册取第 2 拍。"""
        show, body, _, _ = open_quiet(self.site)
        action_hold, beat_hold, receipt_hold = hold_evidence(self.site, 'S', 'A', 1)

        first = self.site.act(show, 'A', 1, 'S', status=202)
        self.assertEqual(first['status'], 'pending')

        # S 已成立但证据不可得：G 把第 2 拍调到 45，裁决不确定 → 202。
        pending_g = self.site.gain(show, 2, 45, 'G', status=202)
        self.assertEqual(pending_g['status'], 'pending')
        self.assertEqual(pending_g['reason'], 'quiet_pair_evidence_pending')
        self.assertIn('1:speech:A', pending_g['missing'])

        # 待办原号改参 → 409 绑定冲突。
        self.site.gain(show, 2, 46, 'G', status=409)

        # 另一个请求把第 2 拍设为参考档 60，任何 S 结局下都保住第 2 拍 → 受理。
        h = self.site.gain(show, 2, 60, 'H')
        self.assertEqual((h['request_id'], h['beat'], h['preset']), ('H', 2, 60))

        # 证据恢复：S 确认为实送；原参续办 G → 确定消灭最后基准 → 409 不生效。
        action_hold.release()
        beat_hold.release()
        receipt_hold.release()
        g_conflict = self.site.gain(show, 2, 45, 'G', status=409)
        self.assertEqual(g_conflict['error'], 'quiet_pair_last_candidate_lost')

        played1 = self.site.advance(show, 1, 'bg1')
        played2 = self.site.advance(show, 2, 'bg2')
        self.assertEqual((played1['gain'], played2['gain']), (20, 60))
        self.assertEqual(played2['preset_request_id'], 'H')

        sealed = self.site.seal(show)
        book = self.site.book(sealed['book_id'])
        self.assertEqual(book['quiet_reference'], {
            'beat': 2,
            'reference_preset': 60,
            'background_receipt_id': 'bg2',
            'speech': [
                {'desk': 'A', 'outcome': 'silent', 'source': 'idle', 'request_id': None},
                {'desk': 'B', 'outcome': 'silent', 'source': 'idle', 'request_id': None},
            ],
        })
        # 场册对应行与 quiet_reference 的 speech 形状顺序一致。
        self.assertEqual(book['beats'][1]['speech'], book['quiet_reference']['speech'])
        self.assertEqual([row['beat'] for row in book['beats']], [1, 2])

        # 重开后回读同一场册取签发快照；成功原号同参可复领。
        self.site.restart()
        reread = self.site.book(sealed['book_id'])
        self.assertEqual(reread, book)
        self.assertEqual(self.site.gain(show, 2, 60, 'H'), h)
        replayed_s = self.site.act(show, 'A', 1, 'S')
        self.assertEqual(replayed_s['outcome'], 'sent')
        self.assertEqual(self.site.seal(show)['book_id'], sealed['book_id'])

    def test_rejected_first_delivery_after_45_beat(self):
        """例子第二段：先受理第 2 拍 45 档，随后第 1 拍首次实送须拒绝；
        第 2 拍仍可实播。被拒号查执仍为已知请求的待核状态。"""
        show, _, _, _ = open_quiet(self.site)
        g = self.site.gain(show, 2, 45, 'G2')
        self.assertEqual(g['preset'], 45)

        rejected = self.site.act(show, 'A', 1, 'S1', status=409)
        self.assertEqual(rejected['error'], 'quiet_pair_last_candidate_lost')
        # 被拒送入没有到达口述端：查原执走已知绑定的待核路径（HTTP 202）。
        queried = self.site.receipt(show, 'speech', 'S1', 202)
        self.assertEqual(queried['status'], 'pending')

        # 第 2 拍按 45 照常实播（限幅规则不变：两席静音取原设 45）。
        played2 = self.site.advance(show, 2, 'bg2')
        self.assertEqual((played2['preset'], played2['gain']), (45, 45))
        # 第 2 拍已播且首执为 45，不能再对该拍调档（原规则优先于保护裁决）。
        self.site.gain(show, 2, 60, 'H2', status=409)

    def test_same_id_delivery_recovers_after_backup_reference_created(self):
        """第 1 拍送入在第 2 拍为 45 时被拒；先把未播的第 2 拍调成参考档 60，
        再以原号同参提交该送入即受理，全程可封册并取第 2 拍为基准。"""
        show, _, _, _ = open_quiet(self.site)
        self.site.gain(show, 2, 45, 'G2')
        self.site.act(show, 'A', 1, 'S1', status=409)
        # 第 2 拍尚未实播：新调档 H@60 在任何结局下都保住第 2 拍。
        self.site.gain(show, 2, 60, 'H60')
        delivered = self.site.act(show, 'A', 1, 'S1')
        self.assertEqual(delivered['outcome'], 'sent')
        self.assertEqual(self.site.advance(show, 1, 'bg1')['gain'], 20)
        self.assertEqual(self.site.advance(show, 2, 'bg2')['gain'], 60)
        book = self.site.book(self.site.seal(show)['book_id'])
        self.assertEqual(book['quiet_reference']['beat'], 2)
        self.assertEqual(book['quiet_reference']['background_receipt_id'], 'bg2')
        self.assertEqual(book['beats'][0]['speech'][0]['request_id'], 'S1')

    def test_cover_both_beats_change_at_first_is_rejected(self):
        """例子第三段首句：两拍均未播且无口述，从第 1 拍改 45 覆盖两拍，须拒绝。"""
        show, _, _, _ = open_quiet(self.site)
        error = self.site.gain(show, 1, 45, 'G1', status=409)
        self.assertEqual(error['error'], 'quiet_pair_last_candidate_lost')
        # 操作不生效：第 1 拍实播仍为开场原设 60。
        played = self.site.advance(show, 1, 'bg1')
        self.assertEqual((played['preset'], played['gain']), (60, 60))

    def test_play_second_at_reference_then_change_first_accepted(self):
        """例子第三段次句：先把第 2 拍按 60 静音实播，再从第 1 拍改 45，
        可以受理；第 2 拍原首执仍作基准。"""
        show, _, _, _ = open_quiet(self.site)
        played2 = self.site.advance(show, 2, 'bg2')
        self.assertEqual((played2['preset'], played2['gain']), (60, 60))

        g1 = self.site.gain(show, 1, 45, 'G1')
        self.assertEqual((g1['beat'], g1['preset']), (1, 45))
        played1 = self.site.advance(show, 1, 'bg1')
        self.assertEqual((played1['preset'], played1['gain']), (45, 45))

        book = self.site.book(self.site.seal(show)['book_id'])
        self.assertEqual(book['quiet_reference']['beat'], 2)
        self.assertEqual(book['quiet_reference']['background_receipt_id'], 'bg2')
        self.assertEqual(book['quiet_reference']['reference_preset'], 60)
        self.assertTrue(all(f['outcome'] == 'silent' for f in book['quiet_reference']['speech']))

    def test_limit_equal_reference_picks_quiet_second_beat(self):
        """原设与限幅都为 60：第 1 拍有口述、第 2 拍静音，虽都实播 60，
        场册只能取第 2 拍。"""
        show, _, _, _ = open_quiet(
            self.site, publication=dict(first_beat=1, last_beat=2, default_preset=60, limit=60))
        self.site.act(show, 'A', 1, 'A1')
        played1 = self.site.advance(show, 1, 'bg1')
        played2 = self.site.advance(show, 2, 'bg2')
        self.assertEqual([played1['gain'], played2['gain']], [60, 60])
        book = self.site.book(self.site.seal(show)['book_id'])
        self.assertEqual(book['quiet_reference']['beat'], 2)
        self.assertEqual(book['quiet_reference']['background_receipt_id'], 'bg2')
        self.assertEqual(book['beats'][0]['speech'][0]['request_id'], 'A1')
        self.assertTrue(all(f['outcome'] == 'silent' for f in book['beats'][1]['speech']))

    def test_quiet_reference_keeps_end_provenance(self):
        """结束所证的静音保留结束原号；两拍均合格时取拍号最小的第 1 拍。"""
        show, _, _, _ = open_quiet(self.site)
        self.site.act(show, 'A', 1, 'A-end', action='end')
        self.site.advance(show, 1, 'bg1')
        self.site.advance(show, 2, 'bg2')
        book = self.site.book(self.site.seal(show)['book_id'])
        qr = book['quiet_reference']
        self.assertEqual(qr['beat'], 1)
        self.assertEqual(qr['background_receipt_id'], 'bg1')
        self.assertEqual(qr['speech'][0],
                         {'desk': 'A', 'outcome': 'silent', 'source': 'end',
                          'request_id': 'A-end'})
        self.assertEqual(qr['speech'][1],
                         {'desk': 'B', 'outcome': 'silent', 'source': 'idle', 'request_id': None})


class QuietPairUncertaintyTests(HttpCase):
    def test_pending_gain_can_continue_after_evidence_and_replay_conflict(self):
        """S 以 request 扣住（尚未到达口述端）时 G@45 返 202；放行后 S 实送，
        续办 G 仍 409；随后用 H@60 保住第 2 拍并走完全程。"""
        show, _, _, _ = open_quiet(self.site)
        held_s = self.site.gate.hold('/internal/action', 'request', request_id='S')
        self.site.act(show, 'A', 1, 'S', status=202)
        g = self.site.gain(show, 2, 45, 'G', status=202)
        self.assertEqual(g['status'], 'pending')
        released = held_s.release()
        self.assertEqual((released[0][0], released[0][1]['outcome']), (200, 'sent'))

        self.site.gain(show, 2, 45, 'G', status=409)
        self.site.gain(show, 2, 60, 'H')
        self.assertEqual(self.site.advance(show, 1, 'bg1')['gain'], 20)
        self.assertEqual(self.site.advance(show, 2, 'bg2')['gain'], 60)
        book = self.site.book(self.site.seal(show)['book_id'])
        self.assertEqual(book['quiet_reference']['beat'], 2)

    def test_receipt_query_is_read_only_and_does_not_advance(self):
        show, _, _, _ = open_quiet(self.site)
        self.site.receipt(show, 'speech', 'nope', 404)
        self.site.receipt(show, 'background', 'bg1', 404)
        # 没有任何推进首执；直接封册仍缺全部背景拍。
        seal = self.site.seal(show, status=202)
        self.assertIn('1:background', seal['missing'])
        self.assertIn('2:background', seal['missing'])

    def test_pre_pair_gain_covers_protected_pair(self):
        """保护对为 (2,3)：生效拍 1 的调档实际覆盖两拍，无锚点时拒绝；
        第 2 拍先按 60 静音实播留下原首执后，同一覆盖调档可受理。"""
        show, _, _, _ = open_quiet(
            self.site, publication=dict(first_beat=1, last_beat=4, default_preset=60, limit=20),
            quiet_pair={'first_beat': 2, 'reference_preset': 60})
        self.site.gain(show, 1, 45, 'pre45', status=409)
        # 第 2 拍先静音实播，原首执 60 成为不可变锚点。
        self.assertEqual(self.site.advance(show, 2, 'bg2')['preset'], 60)
        accepted = self.site.gain(show, 1, 45, 'pre45-after')
        self.assertEqual((accepted['beat'], accepted['preset']), (1, 45))
        # 覆盖的未播第 3 拍按该调档计算为 45。
        played3 = self.site.advance(show, 3, 'bg3')
        self.assertEqual(played3['preset'], 45)

    def test_delivery_outside_pair_follows_original_path(self):
        """保护对 (2,3) 内出现被拒送入的残留绑定，不影响对之外第 1 拍的送入。"""
        show, _, _, _ = open_quiet(
            self.site, publication=dict(first_beat=1, last_beat=4, default_preset=60, limit=20),
            quiet_pair={'first_beat': 2, 'reference_preset': 60})
        # 第 3 拍调成 45（保护对的后一拍），第 2 拍成为唯一候选。
        self.site.gain(show, 3, 45, 'G3')
        # 第 2 拍首次送入会消灭最后候选 → 409，且未达口述端。
        self.site.act(show, 'A', 2, 'A2-blocked', status=409)
        # 对之外的第 1 拍送入照常受理并实送、限幅。
        outside = self.site.act(show, 'A', 1, 'A1-outside')
        self.assertEqual(outside['outcome'], 'sent')
        played1 = self.site.advance(show, 1, 'bg1')
        self.assertEqual((played1['preset'], played1['gain']), (60, 20))

    def test_late_delivery_after_idle_cutoff_closes_normally(self):
        """保护场中拍 1 已静音实播后到达的首次送入，原规则结案为 not_sent，
        保护层不拦截；场册仍取最早合格拍 1，静音出处沿用空值。"""
        show, _, _, _ = open_quiet(self.site)
        self.site.advance(show, 1, 'bg1')
        self.site.advance(show, 2, 'bg2')
        late = self.site.act(show, 'A', 1, 'late-A1')
        self.assertEqual((late['outcome'], late['reason']), ('not_sent', 'beat_closed'))
        book = self.site.book(self.site.seal(show)['book_id'])
        self.assertEqual(book['quiet_reference']['beat'], 1)
        self.assertEqual(book['quiet_reference']['background_receipt_id'], 'bg1')
        self.assertEqual(book['quiet_reference']['speech'][0],
                         {'desk': 'A', 'outcome': 'silent', 'source': 'idle', 'request_id': None})
