"""管理员接替、退出与应急恢复的业务规则测试。"""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from coop_directory import (
    Directory,
    DirectoryError,
    MembershipError,
    RuleError,
)
from coop_directory.engine import ACTIVE, NORMAL, PENDING, RECOVERY_ONLY, REJECTED

RECORDS = Path(__file__).resolve().parent.parent / 'records'


def co_op_a(**overrides):
    """co-op-a：p1 有两个账号；p2、p3 各一个；p4 待任。"""
    admins = [
        {'id': 'a-main', 'org': 'co-op-a', 'person': 'p1', 'account': 'p1-office',
         'effective': True, 'proof_until': 78},
        {'id': 'a-alias', 'org': 'co-op-a', 'person': 'p1', 'account': 'p1-mobile',
         'effective': True, 'proof_until': 76},
        {'id': 'a-second', 'org': 'co-op-a', 'person': 'p2', 'account': 'p2-a',
         'effective': True, 'proof_until': 90},
        {'id': 'a-third', 'org': 'co-op-a', 'person': 'p3', 'account': 'p3-a',
         'effective': True, 'proof_until': 90},
        {'id': 'a-candidate', 'org': 'co-op-a', 'person': 'p4', 'account': 'p4-a',
         'effective': True, 'proof_until': 99, 'granted_at': None},
        {'id': 'a-candidate-alt', 'org': 'co-op-a', 'person': 'p4', 'account': 'p4-alt',
         'effective': True, 'proof_until': 98, 'granted_at': None},
        {'id': 'b-shared', 'org': 'co-op-b', 'person': 'p2', 'account': 'p2-b',
         'effective': True, 'proof_until': 90},
        {'id': 'b-admin', 'org': 'co-op-b', 'person': 'p5', 'account': 'p5-b',
         'effective': True, 'proof_until': 90},
        {'id': 'b-candidate', 'org': 'co-op-b', 'person': 'p4', 'account': 'p4-b',
         'effective': True, 'proof_until': 99, 'granted_at': None},
        {'id': 'a-new', 'org': 'co-op-a', 'person': 'p6', 'account': 'p6-a',
         'effective': True, 'proof_until': 99, 'granted_at': None},
    ]
    contacts = [
        {'id': 'r1', 'org': 'co-op-a', 'person': 'external-1', 'account': 'ext-1',
         'from_minute': 15, 'until': 95},
        {'id': 'r2', 'org': 'co-op-a', 'person': 'external-2', 'account': 'ext-2',
         'from_minute': 19, 'until': 96},
        {'id': 'r3', 'org': 'co-op-b', 'person': 'external-3', 'account': 'ext-3',
         'from_minute': 20, 'until': 97},
    ]
    admins = overrides.pop('admins', admins)
    contacts = overrides.pop('contacts', contacts)
    changes = overrides.pop('changes', [])
    return Directory(admins, changes, contacts)


def by_id(directory, change_id):
    return next(change for change in directory.changes() if change['id'] == change_id)


class AppointmentTests(unittest.TestCase):
    def test_two_independent_admins_confirm_and_appointee_accepts(self):
        directory = co_op_a()
        change = directory.submit_appoint('co-op-a', 'p4', 45)
        directory.confirm(change['id'], 'p2-a', 46)
        directory.confirm(change['id'], 'p3-a', 47)
        directory.accept(change['id'], 'p4-a', 48)
        self.assertNotIn('p4', {entry['person'] for entry in directory.admins_on_duty('co-op-a', 47)})
        directory.activate(change['id'], 48)
        self.assertIn('p4', {entry['person'] for entry in directory.admins_on_duty('co-op-a', 48)})

    def test_same_login_cannot_confirm_twice(self):
        directory = co_op_a()
        change = directory.submit_appoint('co-op-a', 'p4', 45)
        directory.confirm(change['id'], 'p2-a', 46)
        with self.assertRaises(RuleError):
            directory.confirm(change['id'], 'p2-a', 47)

    def test_one_person_two_aliases_does_not_count_as_two(self):
        directory = co_op_a()
        change = directory.submit_appoint('co-op-a', 'p4', 45)
        directory.confirm(change['id'], 'p1-office', 46)
        with self.assertRaises(RuleError):
            directory.confirm(change['id'], 'p1-mobile', 47)

    def test_aliases_count_as_one_admin_on_duty(self):
        directory = co_op_a()
        self.assertEqual(directory.admin_count('co-op-a', 30), 3)
        self.assertEqual(
            {entry['person'] for entry in directory.admins_on_duty('co-op-a', 30)},
            {'p1', 'p2', 'p3'},
        )

    def test_candidate_cannot_confirm_own_appointment(self):
        directory = co_op_a()
        change = directory.submit_appoint('co-op-a', 'p4', 45)
        with self.assertRaises(RuleError):
            directory.confirm(change['id'], 'p4-a', 46)

    def test_appointee_not_counted_before_acceptance(self):
        directory = co_op_a()
        change = directory.submit_appoint('co-op-a', 'p4', 45)
        directory.confirm(change['id'], 'p2-a', 46)
        directory.confirm(change['id'], 'p3-a', 47)
        self.assertNotIn('p4', {entry['person'] for entry in directory.admins_on_duty('co-op-a', 47)})
        with self.assertRaises(RuleError):
            directory.activate(change['id'], 47)

    def test_pending_change_cannot_approve_another_change(self):
        directory = co_op_a()
        appointment = directory.submit_appoint('co-op-a', 'p4', 45)
        directory.confirm(appointment['id'], 'p2-a', 46)
        directory.confirm(appointment['id'], 'p3-a', 47)
        directory.accept(appointment['id'], 'p4-a', 48)
        # 尚未生效的接替人不能拿来确认别人的退出。
        exit_change = directory.submit_exit('co-op-a', 'p2', 49)
        with self.assertRaises(MembershipError):
            directory.confirm(exit_change['id'], 'p4-a', 50)

    def test_expired_proof_blocks_activation(self):
        directory = co_op_a()
        change = directory.submit_appoint('co-op-a', 'p4', 45)
        directory.confirm(change['id'], 'p2-a', 46)
        directory.confirm(change['id'], 'p3-a', 47)
        directory.accept(change['id'], 'p4-a', 48)
        # p2 的核验到 90 为止，90 这个结束时刻不计入有效期。
        with self.assertRaises(RuleError):
            directory.activate(change['id'], 90)


    def test_accepts_through_alias_and_records_which_account(self):
        directory = co_op_a()
        change = directory.submit_appoint('co-op-a', 'p4', 40)
        directory.confirm(change['id'], 'p2-a', 41)
        directory.confirm(change['id'], 'p3-a', 42)
        directory.accept(change['id'], 'p4-alt', 43)
        directory.activate(change['id'], 43)
        grants = {
            record['id']: record.get('granted_at')
            for record in directory.to_records()['admins'] if record['person'] == 'p4'
        }
        self.assertEqual(grants, {'a-candidate': None, 'a-candidate-alt': 43,
                                  'b-candidate': None})
        self.assertIn('p4', {entry['person'] for entry in directory.admins_on_duty('co-op-a', 43)})


    def test_two_resignations_that_would_cancel_each_other_leave_pair_intact(self):
        directory = co_op_a()
        first = directory.submit_exit('co-op-a', 'p2', 40)
        second = directory.submit_exit('co-op-a', 'p3', 41)
        directory.confirm(first['id'], 'p1-office', 42)
        directory.confirm(first['id'], 'p3-a', 43)
        directory.confirm(second['id'], 'p1-mobile', 44)
        directory.confirm(second['id'], 'p2-a', 45)
        directory.activate(first['id'], 46)
        # 两位辞任人的确认互相依赖已被打破：p2 离任后不能再确认 p3 的退出。
        with self.assertRaises(RuleError):
            directory.activate(second['id'], 47)
        self.assertEqual(
            {entry['person'] for entry in directory.admins_on_duty('co-op-a', 47)},
            {'p1', 'p3'},
        )


class ExitTests(unittest.TestCase):
    def test_exit_requires_two_confirmers_other_than_subject(self):
        directory = co_op_a()
        change = directory.submit_exit('co-op-a', 'p2', 40)
        with self.assertRaises(RuleError):
            directory.confirm(change['id'], 'p2-a', 41)
        directory.confirm(change['id'], 'p1-office', 42)
        directory.confirm(change['id'], 'p3-a', 43)
        directory.activate(change['id'], 44)
        self.assertNotIn('p2', {entry['person'] for entry in directory.admins_on_duty('co-op-a', 44)})

    def test_two_exits_each_look_fine_alone_but_leave_nobody(self):
        directory = co_op_a()
        first = directory.submit_exit('co-op-a', 'p2', 40)
        second = directory.submit_exit('co-op-a', 'p3', 41)
        for change_id, confirmer in ((first['id'], 'p1-office'), (second['id'], 'p1-mobile')):
            directory.confirm(change_id, confirmer, 42)
        directory.confirm(first['id'], 'p3-a', 43)
        directory.confirm(second['id'], 'p2-a', 44)
        directory.activate(first['id'], 48)
        # 只剩 p1 和 p3；再退 p3 就只剩 p1，必须拦住。
        with self.assertRaises(RuleError):
            directory.activate(second['id'], 48)
        self.assertEqual(directory.admin_count('co-op-a', 48), 2)

    def test_exit_blocked_when_remaining_admins_share_a_person(self):
        directory = co_op_a()
        directory.record_revocation('co-op-a', 'p3', 30)
        exit_change = directory.submit_exit('co-op-a', 'p2', 40)
        directory.confirm(exit_change['id'], 'p1-office', 41)
        with self.assertRaises(MembershipError):
            directory.confirm(exit_change['id'], 'p3-a', 42)

        normal = co_op_a()
        change = normal.submit_exit('co-op-a', 'p2', 40)
        normal.confirm(change['id'], 'p1-office', 41)
        normal.confirm(change['id'], 'p3-a', 42)
        normal.record_revocation('co-op-a', 'p3', 43)
        with self.assertRaises(RuleError):
            normal.activate(change['id'], 44)

    def test_two_sequential_exits_stop_before_the_last_pair(self):
        directory = co_op_a()
        appointment = directory.submit_appoint('co-op-a', 'p4', 40)
        directory.confirm(appointment['id'], 'p2-a', 41)
        directory.confirm(appointment['id'], 'p3-a', 42)
        directory.accept(appointment['id'], 'p4-alt', 43)
        directory.activate(appointment['id'], 43)
        first = directory.submit_exit('co-op-a', 'p2', 44)
        directory.confirm(first['id'], 'p1-office', 45)
        directory.confirm(first['id'], 'p3-a', 46)
        directory.activate(first['id'], 47)
        second = directory.submit_exit('co-op-a', 'p3', 48)
        directory.confirm(second['id'], 'p1-mobile', 49)
        directory.confirm(second['id'], 'p4-alt', 50)
        # p2 已离任、p3 再退，只剩 p1 与 p4：恰好两位，仍可办理。
        directory.activate(second['id'], 51)
        self.assertEqual(
            {entry['person'] for entry in directory.admins_on_duty('co-op-a', 51)},
            {'p1', 'p4'},
        )

    def test_exit_gives_successor_workable_handoff(self):
        directory = co_op_a()
        appointment = directory.submit_appoint('co-op-a', 'p4', 44)
        directory.confirm(appointment['id'], 'p2-a', 45)
        directory.confirm(appointment['id'], 'p3-a', 46)
        directory.accept(appointment['id'], 'p4-a', 47)
        directory.activate(appointment['id'], 47)
        exit_change = directory.submit_exit('co-op-a', 'p2', 48)
        directory.confirm(exit_change['id'], 'p1-office', 49)
        directory.confirm(exit_change['id'], 'p3-a', 50)
        directory.activate(exit_change['id'], 51)
        handoff = directory.handoff('co-op-a', 51)
        self.assertEqual({entry['person'] for entry in handoff['admins']}, {'p1', 'p3', 'p4'})
        self.assertEqual(handoff['mode'], NORMAL)


class RecoveryTests(unittest.TestCase):
    def _recover_to_two(self):
        """p2、p3 都被撤权，只剩 p1；外部联系人恢复 p4 并把 p1 接回两位。"""
        directory = co_op_a()
        directory.record_revocation('co-op-a', 'p2', 30, 'missing')
        directory.record_revocation('co-op-a', 'p3', 30, 'missing')
        self.assertEqual(directory.mode('co-op-a', 30), RECOVERY_ONLY)
        change = directory.submit_recovery('co-op-a', 'p4', 31)
        directory.confirm(change['id'], 'ext-1', 32)
        directory.confirm(change['id'], 'ext-2', 33)
        directory.accept(change['id'], 'p4-a', 34)
        directory.activate(change['id'], 34)
        return directory, change

    def test_revoked_admin_loses_authority_immediately(self):
        directory = co_op_a()
        directory.record_revocation('co-op-a', 'p3', 30)
        self.assertNotIn(
            'p3', {entry['person'] for entry in directory.admins_on_duty('co-op-a', 30)}
        )
        self.assertEqual(directory.mode('co-op-a', 30), NORMAL)  # 仍有 p1/p2 两位

    def test_below_two_after_revocation_enters_recovery_only(self):
        directory = co_op_a()
        directory.record_revocation('co-op-a', 'p2', 30)
        directory.record_revocation('co-op-a', 'p3', 30)
        self.assertEqual(directory.mode('co-op-a', 30), RECOVERY_ONLY)
        with self.assertRaises(RuleError):
            directory.submit_appoint('co-op-a', 'p4', 31)
        with self.assertRaises(RuleError):
            directory.submit_exit('co-op-a', 'p1', 31)

    def test_recovery_needs_two_contacts_and_acceptance(self):
        directory = co_op_a()
        directory.record_revocation('co-op-a', 'p2', 30)
        directory.record_revocation('co-op-a', 'p3', 30)
        change = directory.submit_recovery('co-op-a', 'p4', 31)
        directory.confirm(change['id'], 'ext-1', 32)
        with self.assertRaises(RuleError):
            directory.activate(change['id'], 33)
        directory.confirm(change['id'], 'ext-2', 33)
        with self.assertRaises(RuleError):
            directory.activate(change['id'], 34)
        directory.accept(change['id'], 'p4-a', 35)
        directory.activate(change['id'], 35)
        self.assertEqual(directory.mode('co-op-a', 35), NORMAL)
        self.assertEqual(directory.admin_count('co-op-a', 35), 2)

    def test_contact_cannot_reuse_own_account(self):
        directory = co_op_a()
        directory.record_revocation('co-op-a', 'p2', 30)
        directory.record_revocation('co-op-a', 'p3', 30)
        change = directory.submit_recovery('co-op-a', 'p4', 31)
        directory.confirm(change['id'], 'ext-1', 32)
        with self.assertRaises(RuleError):
            directory.confirm(change['id'], 'ext-1', 33)

    def test_admin_cannot_confirm_recovery(self):
        directory = co_op_a()
        directory.record_revocation('co-op-a', 'p2', 30)
        directory.record_revocation('co-op-a', 'p3', 30)
        change = directory.submit_recovery('co-op-a', 'p4', 31)
        with self.assertRaises(MembershipError):
            directory.confirm(change['id'], 'p1-office', 32)

    def test_contact_qualification_checked_at_activation(self):
        directory = co_op_a()
        directory.record_revocation('co-op-a', 'p2', 30)
        directory.record_revocation('co-op-a', 'p3', 30)
        change = directory.submit_recovery('co-op-a', 'p4', 31)
        directory.confirm(change['id'], 'ext-1', 32)
        directory.confirm(change['id'], 'ext-2', 33)
        directory.accept(change['id'], 'p4-a', 34)
        # ext-1 的资格到 95 结束；96 已过期。
        with self.assertRaises(RuleError):
            directory.activate(change['id'], 96)

    def test_recovery_scope_does_not_cover_normal_appointments(self):
        directory, change = self._recover_to_two()
        self.assertEqual(change.get('rule'), 'two-external-contacts')
        with self.assertRaises(RuleError):
            directory.submit_recovery('co-op-a', 'p6', 36)  # 已恢复，不再是恢复状态
        normal = directory.submit_appoint('co-op-a', 'p6', 36)
        self.assertIsNone(normal.get('rule'))

    def test_recovery_rejects_stale_pending_changes(self):
        directory = co_op_a()
        pending_exit = directory.submit_exit('co-op-a', 'p2', 30)
        directory.confirm(pending_exit['id'], 'p1-office', 31)
        directory.record_revocation('co-op-a', 'p2', 32)
        directory.record_revocation('co-op-a', 'p3', 33)
        change = directory.submit_recovery('co-op-a', 'p4', 34)
        directory.confirm(change['id'], 'ext-1', 35)
        directory.confirm(change['id'], 'ext-2', 36)
        directory.accept(change['id'], 'p4-a', 37)
        directory.activate(change['id'], 37)
        self.assertEqual(by_id(directory, pending_exit['id'])['status'], REJECTED)

    def test_one_revocation_needs_only_successor_to_reach_two(self):
        directory = co_op_a()
        directory.record_revocation('co-op-a', 'p3', 30)
        # 撤权后 p1、p2 仍在岗，尚未少于两位，普通接替即可补位。
        self.assertEqual(directory.mode('co-op-a', 30), NORMAL)
        change = directory.submit_appoint('co-op-a', 'p4', 31)
        directory.confirm(change['id'], 'p1-office', 32)
        directory.confirm(change['id'], 'p2-a', 33)
        directory.accept(change['id'], 'p4-a', 34)
        directory.activate(change['id'], 34)
        self.assertEqual(directory.mode('co-op-a', 34), NORMAL)
        self.assertEqual(
            {entry['person'] for entry in directory.admins_on_duty('co-op-a', 34)},
            {'p1', 'p2', 'p4'},
        )


class CorrectionTests(unittest.TestCase):
    def test_later_correction_does_not_rewrite_completed_exit(self):
        directory = co_op_a()
        change = directory.submit_exit('co-op-a', 'p2', 40)
        directory.confirm(change['id'], 'p1-office', 41)
        directory.confirm(change['id'], 'p3-a', 42)
        directory.activate(change['id'], 43)
        # 事后把 p2 的退出更正为撤权登记错误之类，已生效退出仍保留。
        directory.record_revocation('co-op-a', 'p2', 44, 'corrected')
        self.assertEqual(by_id(directory, change['id'])['status'], ACTIVE)
        self.assertEqual(by_id(directory, change['id'])['effective_at'], 43)

    def test_corrected_name_list_does_not_revive_past_handoff(self):
        directory = co_op_a()
        change = directory.submit_appoint('co-op-a', 'p4', 45)
        directory.confirm(change['id'], 'p2-a', 46)
        directory.confirm(change['id'], 'p3-a', 47)
        directory.accept(change['id'], 'p4-a', 48)
        directory.activate(change['id'], 48)
        granted_at = directory.admins_on_duty('co-op-a', 49)[0]
        # 事后把批准人之一的核验缩短，已生效的接替仍在岗。
        directory._admins['a-second']['proof_until'] = 20
        self.assertIn('p4', {entry['person'] for entry in directory.admins_on_duty('co-op-a', 49)})
        self.assertEqual(by_id(directory, change['id'])['status'], ACTIVE)

    def test_contact_losing_qualification_does_not_rewrite_past_recovery(self):
        directory = co_op_a()
        directory.record_revocation('co-op-a', 'p2', 30)
        directory.record_revocation('co-op-a', 'p3', 30)
        change = directory.submit_recovery('co-op-a', 'p4', 31)
        directory.confirm(change['id'], 'ext-1', 32)
        directory.confirm(change['id'], 'ext-2', 33)
        directory.accept(change['id'], 'p4-a', 34)
        directory.activate(change['id'], 34)
        directory._contacts['r1']['revoked_at'] = 35
        self.assertEqual(by_id(directory, change['id'])['status'], ACTIVE)
        self.assertEqual(directory.mode('co-op-a', 36), NORMAL)


class SharedDutyTests(unittest.TestCase):
    def test_shared_person_acts_separately_per_coop(self):
        directory = co_op_a()
        self.assertEqual(directory.mode('co-op-a', 30), NORMAL)
        self.assertEqual(directory.mode('co-op-b', 30), NORMAL)
        # p2 在 co-op-b 的账号不能办理 co-op-a 的事项。
        change = directory.submit_appoint('co-op-a', 'p4', 45)
        with self.assertRaises(MembershipError):
            directory.confirm(change['id'], 'p2-b', 46)
        # p2 在 co-op-b 被撤权不影响 co-op-a。
        directory.record_revocation('co-op-b', 'p2', 47)
        self.assertNotIn(
            'p2', {entry['person'] for entry in directory.admins_on_duty('co-op-b', 47)}
        )
        self.assertIn(
            'p2', {entry['person'] for entry in directory.admins_on_duty('co-op-a', 47)}
        )

    def test_shared_person_recovery_is_per_coop(self):
        directory = co_op_a()
        directory.record_revocation('co-op-b', 'p5', 30)
        self.assertEqual(directory.mode('co-op-b', 30), RECOVERY_ONLY)
        change = directory.submit_recovery('co-op-b', 'p4', 31)
        # co-op-a 的恢复联系人不能办理 co-op-b。
        with self.assertRaises(MembershipError):
            directory.confirm(change['id'], 'ext-1', 32)


class HandoffAndRecordsTests(unittest.TestCase):
    def test_handoff_lists_pending_and_invalid(self):
        directory = co_op_a()
        waiting = directory.submit_appoint('co-op-a', 'p4', 45)
        directory.confirm(waiting['id'], 'p1-office', 46)
        handoff = directory.handoff('co-op-a', 50)
        self.assertEqual(handoff['mode'], NORMAL)
        self.assertEqual(
            [change['id'] for change in handoff['awaiting_other_confirmer']],
            [waiting['id']],
        )
        self.assertEqual(handoff['needs_rework'], [])
        # p1 的核验到 78 结束，80 时该确认人已无资格，待办应转入补办。
        directory.refresh(80)
        handoff = directory.handoff('co-op-a', 80)
        self.assertEqual(handoff['pending'], [])
        self.assertEqual([change['id'] for change in handoff['invalid']], [waiting['id']])

    def test_rework_change_kept_and_reissued(self):
        directory = co_op_a()
        stale = directory.submit_appoint('co-op-a', 'p4', 45)
        directory.confirm(stale['id'], 'p1-office', 46)
        rejected = directory.refresh(80)
        self.assertEqual([change['id'] for change in rejected], [stale['id']])
        self.assertEqual(directory.invalid('co-op-a')[0]['status'], REJECTED)
        self.assertEqual(directory.pending('co-op-a'), [])
        replacement = directory.submit_appoint('co-op-a', 'p4', 81)
        self.assertNotEqual(replacement['id'], stale['id'])

    def test_invalid_change_kept_for_rework(self):
        directory = co_op_a()
        change = directory.submit_appoint('co-op-a', 'p4', 45)
        directory.reject(change['id'], 46, '资料更正')
        self.assertEqual(directory.invalid('co-op-a')[0]['status'], REJECTED)
        self.assertEqual(directory.pending('co-op-a'), [])

    def test_records_round_trip(self):
        directory = Directory.from_files(RECORDS)
        # p1 的两个账号只算一位；p4 尚未办理任命，不计入在岗。
        self.assertEqual(directory.admin_count('co-op-a', 30), 3)
        with TemporaryDirectory() as tmp:
            directory.save(tmp)
            for name in ('admins', 'changes', 'contacts'):
                saved = json.loads((Path(tmp) / f'{name}.json').read_text(encoding='utf-8'))
                self.assertIsInstance(saved, list)
            reloaded = Directory.from_files(tmp)
            self.assertEqual(reloaded.to_records(), directory.to_records())

    def test_duplicate_id_rejected(self):
        with self.assertRaises(DirectoryError):
            Directory([
                {'id': 'x', 'org': 'o', 'person': 'p', 'account': 'a',
                 'effective': True, 'proof_until': 10},
                {'id': 'x', 'org': 'o', 'person': 'q', 'account': 'b',
                 'effective': True, 'proof_until': 10},
            ])

    def test_unknown_account_is_rejected(self):
        directory = co_op_a()
        change = directory.submit_appoint('co-op-a', 'p4', 45)
        with self.assertRaises(MembershipError):
            directory.confirm(change['id'], 'nobody', 46)


if __name__ == '__main__':
    unittest.main()
