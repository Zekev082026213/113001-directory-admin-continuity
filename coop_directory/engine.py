"""合作社身份目录的管理员接替、退出与应急恢复。

规则摘要
========

* 管理资格在查询/生效时刻按资料核验：记录有效、未被组织撤权、任命已生效、
  当值核验（``proof_until``，结束时刻不计入）仍有效，且未办理退出。
* 普通接替与退出需要两位**不同登录主体、不同人员**的管理员确认。同一人的
  别名账号仍只算一位；任何人不能为自己的晋升签名。
* 接替人必须确认接受任职，且在变更生效后才计入在岗；未生效的接替不能用来
  确认其他变更。
* 退出在生效时复核：办理后同一合作社仍须有至少两位相互独立、核验有效的
  管理员，否则退出不能生效。两人分别看名单都觉得可行、合在一起却无人接手
  的情形因此会被拦住。
* 组织撤权（突然失联或正式撤权）是外部事实，立即生效；即使人数低于两位，
  普通成员仍可登录，但目录管理进入 ``recovery-only``，只接受应急恢复。
* 应急恢复由该合作社两位预先登记、仍在资格期内的外部联系人分别确认接替人；
  其资格只覆盖这一恢复事项。接替人接受且恢复到两位在岗管理员后，才回到
  正常管理，其余待办按当前名册补办。
* 名单或联系人资料更正时，以操作生效时的资料复核；已经生效的交接结论保留
  其当时的生效时刻与依据，不被后来的更正重写。
"""

from __future__ import annotations

import copy
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping, Sequence

APPROVAL_RULE = 'two-independent-admins'
RECOVERY_RULE = 'two-external-contacts'

APPOINT = 'appoint'
EXIT = 'exit'
RECOVERY = 'recovery'

PENDING = 'pending'
ACTIVE = 'active'
REJECTED = 'rejected'
WITHDRAWN = 'withdrawn'
_STATUSES = (PENDING, ACTIVE, REJECTED, WITHDRAWN)

NORMAL = 'normal'
RECOVERY_ONLY = 'recovery-only'

Minute = int


class DirectoryError(Exception):
    """资料或操作请求不合法。"""


class RuleError(DirectoryError):
    """业务规则不允许此操作。"""


class MembershipError(RuleError):
    """操作者不是该合作社当前有资格的办理人。"""


@dataclass
class _View:
    record: dict
    reason: str | None = None

    @property
    def valid(self) -> bool:
        return self.reason is None


def _text(value: object, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise DirectoryError(f'{label} 必填且必须是非空字符串')
    return value


def _minute(value: object, label: str) -> Minute:
    if isinstance(value, bool) or not isinstance(value, int):
        raise DirectoryError(f'{label} 必须是整数分钟')
    return value


def _records(value: object, label: str) -> list:
    if not isinstance(value, list):
        raise DirectoryError(f'{label} 必须是记录数组')
    return value


def _by_id(records: object, label: str) -> dict[str, dict]:
    result: dict[str, dict] = {}
    for record in _records(records, label):
        if not isinstance(record, dict):
            raise DirectoryError(f'{label} 中存在非对象记录')
        ident = _text(record.get('id'), f'{label} 记录编号')
        if ident in result:
            raise DirectoryError(f'{label} 含重复编号 {ident!r}')
        result[ident] = record
    return result


def _account(record: Mapping) -> str:
    """登录主体；联系人未登记账号时退回其登记编号。"""
    value = record.get('account')
    return value if isinstance(value, str) and value else record['id']


class Directory:
    """加载一组合作社资料，办理接替、确认、退出和应急恢复。

    三个参数对应 ``records/admins.json``、``records/changes.json`` 与
    ``records/contacts.json``。构造时校验结构并复制输入，不修改调用方对象。
    """

    def __init__(
        self,
        admins: Sequence[Mapping],
        changes: Sequence[Mapping] = (),
        contacts: Sequence[Mapping] = (),
    ) -> None:
        self._admins = copy.deepcopy(_by_id(admins, 'admins'))
        self._changes = copy.deepcopy(_by_id(changes, 'changes'))
        self._contacts = copy.deepcopy(_by_id(contacts, 'contacts'))
        self._validate_admins()
        self._validate_contacts()
        self._validate_changes()

    # ------------------------------------------------------------------
    # 载入与结构校验
    # ------------------------------------------------------------------
    @classmethod
    def from_files(cls, records_dir) -> 'Directory':
        directory = Path(records_dir)

        def load(name: str) -> list:
            path = directory / name
            try:
                data = json.loads(path.read_text(encoding='utf-8'))
            except FileNotFoundError as error:
                raise DirectoryError(f'缺少资料文件 {path.name}') from error
            if not isinstance(data, list):
                raise DirectoryError(f'{path.name} 应为记录数组')
            return data

        return cls(load('admins.json'), load('changes.json'), load('contacts.json'))

    def _validate_admins(self) -> None:
        for record in self._admins.values():
            ident = record['id']
            _text(record.get('org'), f'admin {ident} 的 org')
            _text(record.get('person'), f'admin {ident} 的 person')
            _text(record.get('account'), f'admin {ident} 的 account')
            if not isinstance(record.get('effective'), bool):
                raise DirectoryError(f'admin {ident} 的 effective 必须是布尔值')
            _minute(record.get('proof_until'), f'admin {ident} 的 proof_until')
            if 'granted_at' in record and record['granted_at'] is not None:
                _minute(record['granted_at'], f'admin {ident} 的 granted_at')
            for key in ('revoked_at',):
                if record.get(key) is not None:
                    _minute(record[key], f'admin {ident} 的 {key}')
            if record.get('revoked_reason') is not None \
                    and not isinstance(record['revoked_reason'], str):
                raise DirectoryError(f'admin {ident} 的 revoked_reason 必须是字符串')

    def _validate_contacts(self) -> None:
        for record in self._contacts.values():
            ident = record['id']
            _text(record.get('org'), f'contact {ident} 的 org')
            _text(record.get('person'), f'contact {ident} 的 person')
            if record.get('account') is not None:
                _text(record['account'], f'contact {ident} 的 account')
            _minute(record.get('from_minute', 0), f'contact {ident} 的 from_minute')
            if record.get('until') is not None:
                _minute(record['until'], f'contact {ident} 的 until')
            if record.get('revoked_at') is not None:
                _minute(record['revoked_at'], f'contact {ident} 的 revoked_at')

    def _validate_changes(self) -> None:
        for record in self._changes.values():
            ident = record['id']
            if record.get('type') not in (APPOINT, EXIT, RECOVERY):
                raise DirectoryError(f'change {ident} 的 type 必须是 appoint/exit/recovery')
            _text(record.get('org'), f'change {ident} 的 org')
            _text(record.get('subject'), f'change {ident} 的 subject')
            _minute(record.get('at'), f'change {ident} 的 at')
            if record.get('status', PENDING) not in _STATUSES:
                raise DirectoryError(f'change {ident} 的 status 无效')
            for signature in _records(record.get('signatures', []), f'change {ident} 的 signatures'):
                if not isinstance(signature, dict):
                    raise DirectoryError(f'change {ident} 的签名必须是对象')
                _text(signature.get('account'), f'change {ident} 签名的 account')
                _text(signature.get('signer'), f'change {ident} 签名的 signer')
                _text(signature.get('person'), f'change {ident} 签名的 person')
                _minute(signature.get('at'), f'change {ident} 签名的 at')
                if signature.get('role') not in ('admin', 'contact'):
                    raise DirectoryError(f'change {ident} 签名的 role 无效')
                proof = signature.get('proof')
                if not isinstance(proof, dict):
                    raise DirectoryError(f'change {ident} 的签名须附 proof 核验快照')
                if proof.get('admin_id') is None and proof.get('contact_id') is None:
                    raise DirectoryError(f'change {ident} 的签名快照缺少核验对象编号')
                if proof.get('admin_id') is not None:
                    _text(proof['admin_id'], f'change {ident} proof.admin_id')
                if proof.get('contact_id') is not None:
                    _text(proof['contact_id'], f'change {ident} proof.contact_id')
                if proof.get('proof_until') is not None:
                    _minute(proof['proof_until'], f'change {ident} proof.proof_until')
                if proof.get('until') is not None:
                    _minute(proof['until'], f'change {ident} proof.until')
            for key in ('accepted_at', 'effective_at', 'decided_at', 'revoked_at'):
                if record.get(key) is not None:
                    _minute(record[key], f'change {ident} 的 {key}')

    # ------------------------------------------------------------------
    # 业务时钟与记录视图
    # ------------------------------------------------------------------
    @property
    def current_minute(self) -> Minute:
        """业务时钟：已登记动作与撤权事实中最大的时间点。

        证明/联系人的截止时刻是期限而不是事件，不参与推进时钟。
        """
        values: list[int] = []
        for change in self._changes.values():
            values.append(change['at'])
            for key in ('accepted_at', 'effective_at', 'decided_at'):
                if change.get(key) is not None:
                    values.append(change[key])
            values.extend(signature['at'] for signature in change.get('signatures', []))
        for record in self._admins.values():
            if record.get('revoked_at') is not None:
                values.append(record['revoked_at'])
        for record in self._contacts.values():
            if record.get('revoked_at') is not None:
                values.append(record['revoked_at'])
        return max(values, default=0)

    def _status(self, change: Mapping) -> str:
        return change.get('status', PENDING)

    def _pending_appointment(self, org: str, person: str, at: Minute) -> dict | None:
        for change in self._changes.values():
            if change['org'] == org and change['subject'] == person \
                    and change['type'] in (APPOINT, RECOVERY) \
                    and self._status(change) == PENDING and change['at'] <= at:
                return change
        return None

    def _active_exit(self, org: str, person: str, at: Minute) -> dict | None:
        for change in self._changes.values():
            if change['type'] == EXIT and change['org'] == org \
                    and change['subject'] == person and self._status(change) == ACTIVE:
                effective = change.get('effective_at')
                if effective is not None and at >= effective:
                    return change
        return None

    def _admin_view(self, record: Mapping, at: Minute) -> _View:
        if not record.get('effective', False):
            return _View(dict(record), '记录已标记为未生效')
        if record.get('revoked_at') is not None and at >= record['revoked_at']:
            return _View(dict(record), '已被组织正式撤权')
        if 'granted_at' in record:
            granted = record['granted_at']
            if granted is None:
                return _View(dict(record), '任命尚未办理')
            if at < granted:
                return _View(dict(record), '任命尚未到生效时刻')
        if self._pending_appointment(record['org'], record['person'], at) is not None:
            return _View(dict(record), '待审批的接替尚未生效')
        if at >= record['proof_until']:
            return _View(dict(record), '当值核验已过期')
        if self._active_exit(record['org'], record['person'], at) is not None:
            return _View(dict(record), '已办理退出')
        return _View(dict(record))

    def _contact_view(self, record: Mapping, at: Minute) -> _View:
        if record.get('revoked_at') is not None and at >= record['revoked_at']:
            return _View(dict(record), '恢复联系人已失去资格')
        if at < record.get('from_minute', 0):
            return _View(dict(record), '恢复联系人尚未登记生效')
        until = record.get('until')
        if until is not None and at >= until:
            return _View(dict(record), '恢复联系人资格已过期')
        return _View(dict(record))

    # ------------------------------------------------------------------
    # 在岗与运行模式
    # ------------------------------------------------------------------
    def admins_on_duty(self, org: str, at: Minute | None = None) -> list[dict]:
        """返回 ``org`` 当前在岗管理员，按人员归并，并列出可用登录账号。"""
        moment = self.current_minute if at is None else at
        _text(org, 'org')
        grouped: dict[str, dict] = {}
        for record in sorted(self._admins.values(), key=lambda item: item['id']):
            if record['org'] != org:
                continue
            if not self._admin_view(record, moment).valid:
                continue
            entry = grouped.setdefault(
                record['person'],
                {'person': record['person'], 'accounts': [], 'records': []},
            )
            entry['accounts'].append(record['account'])
            entry['records'].append(dict(record))
        return list(grouped.values())

    def admin_count(self, org: str, at: Minute | None = None) -> int:
        return len(self.admins_on_duty(org, at))

    def mode(self, org: str, at: Minute | None = None) -> str:
        """``normal`` 或 ``recovery-only``。

        正常管理需要两位相互独立、核验有效的管理员才能完成确认；当前不足
        两位时普通接替/退出在流程上已无法办理，目录只接受应急恢复。正式撤权
        会使在岗人数立即下降，因而直接触发该状态。
        """
        moment = self.current_minute if at is None else at
        return NORMAL if self.admin_count(org, moment) >= 2 else RECOVERY_ONLY

    def _is_recovery_only(self, org: str, at: Minute) -> bool:
        return self.mode(org, at) == RECOVERY_ONLY

    # ------------------------------------------------------------------
    # 提交
    # ------------------------------------------------------------------
    def _get_change(self, change_id: str) -> dict:
        try:
            return self._changes[change_id]
        except KeyError:
            raise DirectoryError(f'没有变更 {change_id!r}') from None

    def _new_change(self, org: str, subject: str, kind: str, at: Minute) -> dict:
        _text(org, 'org')
        _text(subject, 'subject')
        _minute(at, 'at')
        base = f'{kind}-{org}-{subject}-{at}'
        ident, suffix = base, 1
        while ident in self._changes:
            suffix += 1
            ident = f'{base}-{suffix}'
        change = {
            'id': ident,
            'org': org,
            'subject': subject,
            'type': kind,
            'at': at,
            'signatures': [],
            'accepted_at': None,
            'status': PENDING,
        }
        self._changes[ident] = change
        return change

    def _pending_for(self, org: str, subject: str, kind: str) -> dict | None:
        for change in self._changes.values():
            if change['org'] == org and change['subject'] == subject \
                    and change['type'] == kind and self._status(change) == PENDING:
                return change
        return None

    def _appointee_record(self, org: str, person: str) -> dict | None:
        for record in sorted(self._admins.values(), key=lambda item: item['id']):
            if record['org'] == org and record['person'] == person \
                    and record.get('effective', False):
                return record
        return None

    def submit_appoint(self, org: str, subject: str, at: Minute) -> dict:
        """提交普通接替。须两位独立管理员确认、接替人接受后才可生效。"""
        _text(org, 'org')
        _text(subject, 'subject')
        _minute(at, 'at')
        if self._is_recovery_only(org, at):
            raise RuleError('目录处于只接受恢复的状态，普通接替不能提交')
        if self._pending_for(org, subject, APPOINT) is not None:
            raise RuleError(f'接替人 {subject!r} 已有待办接替')
        if any(entry['person'] == subject for entry in self.admins_on_duty(org, at)):
            raise RuleError(f'{subject!r} 已在岗，无需接替')
        if self._appointee_record(org, subject) is None:
            raise RuleError(f'名册中没有 {subject!r} 在 {org!r} 的待任记录')
        return self._new_change(org, subject, APPOINT, at)

    def submit_exit(self, org: str, subject: str, at: Minute) -> dict:
        """登记管理员辞任。须其本人之外的两位独立管理员确认。"""
        _text(org, 'org')
        _text(subject, 'subject')
        _minute(at, 'at')
        if self._is_recovery_only(org, at):
            raise RuleError('目录处于只接受恢复的状态，普通退出不能提交')
        if self._pending_for(org, subject, EXIT) is not None:
            raise RuleError(f'{subject!r} 已有待办退出')
        if subject not in {entry['person'] for entry in self.admins_on_duty(org, at)}:
            raise RuleError(f'{subject!r} 当前不是在岗管理员，不能登记退出')
        return self._new_change(org, subject, EXIT, at)

    def submit_recovery(self, org: str, subject: str, at: Minute) -> dict:
        """登记应急恢复：为该合作社接替一位管理员。

        只在 ``recovery-only`` 状态可用；须两位预先登记的外部恢复联系人确认。
        恢复资格仅覆盖本事项，不能办理普通接替/退出。
        """
        _text(org, 'org')
        _text(subject, 'subject')
        _minute(at, 'at')
        if not self._is_recovery_only(org, at):
            raise RuleError('尚未失去足够管理员，应急恢复只用于恢复状态')
        if self._pending_for(org, subject, RECOVERY) is not None:
            raise RuleError(f'接替人 {subject!r} 已有待办恢复')
        if self._appointee_record(org, subject) is None:
            raise RuleError(f'名册中没有 {subject!r} 在 {org!r} 的待任记录')
        if any(entry['person'] == subject for entry in self.admins_on_duty(org, at)):
            raise RuleError(f'{subject!r} 已在岗，不能作为恢复接替人')
        change = self._new_change(org, subject, RECOVERY, at)
        change['rule'] = RECOVERY_RULE
        return change

    # ------------------------------------------------------------------
    # 外部撤权
    # ------------------------------------------------------------------
    def record_revocation(self, org: str, person: str, at: Minute,
                          reason: str = 'revoked') -> None:
        """登记组织撤权或突然失联；从 ``at`` 起立即失去管理操作资格。"""
        _text(org, 'org')
        _text(person, 'person')
        _minute(at, 'at')
        _text(reason, 'reason')
        matched = [
            record for record in self._admins.values()
            if record['org'] == org and record['person'] == person
        ]
        if not matched:
            raise DirectoryError(f'名册中没有 {person!r} 在 {org!r} 的记录')
        for record in matched:
            if record.get('revoked_at') is None or at < record['revoked_at']:
                record['revoked_at'] = at
                record['revoked_reason'] = reason

    def restore_record(self, admin_id: str, at: Minute) -> None:
        """更正误登的撤权或恢复资格。

        历史上已生效的结论不因此重写：已办结的退出、恢复仍按当时依据保留；
        这里只让记录自 ``at`` 起重新参与资格核验。
        """
        record = self._admins.get(admin_id)
        if record is None:
            raise DirectoryError(f'没有名册记录 {admin_id!r}')
        _minute(at, 'at')
        revoked = record.get('revoked_at')
        if revoked is not None and at < revoked:
            raise RuleError('更正时刻不能早于撤权登记时刻')
        record.pop('revoked_at', None)
        record.pop('revoked_reason', None)

    # ------------------------------------------------------------------
    # 确认（签名）
    # ------------------------------------------------------------------
    def confirm(self, change_id: str, account: str, at: Minute) -> dict:
        """以当前登录主体确认一项待办变更。"""
        change = self._get_change(change_id)
        _text(account, 'account')
        _minute(at, 'at')
        if self._status(change) != PENDING:
            raise RuleError(f'变更 {change_id!r} 状态为 {self._status(change)!r}，不能再确认')
        if len(change.get('signatures', [])) >= 2:
            raise RuleError('该变更已有两位确认人，无需再确认')
        if change['type'] == RECOVERY:
            return self._confirm_recovery(change, account, at)
        return self._confirm_normal(change, account, at)

    def _find_admin(self, org: str, account: str) -> dict | None:
        for record in self._admins.values():
            if record['org'] == org and record['account'] == account:
                return record
        return None

    def _confirm_normal(self, change: dict, account: str, at: Minute) -> dict:
        org = change['org']
        if self._is_recovery_only(org, at):
            raise RuleError('目录处于只接受恢复的状态，普通变更不能再确认')
        record = self._find_admin(org, account)
        if record is None:
            raise MembershipError(f'账号 {account!r} 不是 {org!r} 的管理员登录主体')
        view = self._admin_view(record, at)
        if not view.valid:
            raise MembershipError(f'账号 {account!r} 当前无管理资格：{view.reason}')
        if record['person'] == change['subject']:
            raise RuleError('变更对象不能确认自己的事项')
        self._check_independence(
            change, person=record['person'], account=record['account'],
            signatures_role='admin',
        )
        change['signatures'].append({
            'account': record['account'],
            'signer': record['person'],
            'person': record['person'],
            'role': 'admin',
            'at': at,
            'proof': {
                'admin_id': record['id'],
                'account': record['account'],
                'org': org,
                'proof_until': record['proof_until'],
            },
        })
        return change

    def _find_contact(self, org: str, account: str) -> dict | None:
        for record in self._contacts.values():
            if record['org'] == org and _account(record) == account:
                return record
        return None

    def _confirm_recovery(self, change: dict, account: str, at: Minute) -> dict:
        org = change['org']
        contact = self._find_contact(org, account)
        if contact is None:
            raise MembershipError(f'账号 {account!r} 不是 {org!r} 的恢复联系人')
        view = self._contact_view(contact, at)
        if not view.valid:
            raise MembershipError(f'恢复联系人 {account!r} 当前无资格：{view.reason}')
        if contact['person'] == change['subject']:
            raise RuleError('接替人不能确认自己的恢复事项')
        self._check_independence(
            change, person=contact['person'], account=_account(contact),
            signatures_role='contact',
        )
        change['signatures'].append({
            'account': _account(contact),
            'signer': contact['person'],
            'person': contact['person'],
            'role': 'contact',
            'at': at,
            'proof': {
                'contact_id': contact['id'],
                'account': _account(contact),
                'org': org,
                'from_minute': contact.get('from_minute', 0),
                'until': contact.get('until'),
            },
        })
        return change

    def _check_independence(self, change: Mapping, person: str, account: str,
                            signatures_role: str) -> None:
        for signature in change.get('signatures', []):
            if signature.get('role') != signatures_role:
                raise RuleError('同一事项只能由同一类确认人办理，不能混用管理员与恢复联系人')
            if signature['account'] == account:
                raise RuleError('同一登录主体不能重复确认，需要另一位独立确认人')
            if signature['person'] == person:
                raise RuleError('同一人不能以多个账号充当两位确认人')

    # ------------------------------------------------------------------
    # 接受任职
    # ------------------------------------------------------------------
    def accept(self, change_id: str, account: str, at: Minute) -> dict:
        """接替人确认接受任职；未接受前不计入在岗。"""
        change = self._get_change(change_id)
        if change['type'] not in (APPOINT, RECOVERY):
            raise RuleError('只有接替或恢复事项需要接替人接受任职')
        if self._status(change) != PENDING:
            raise RuleError(f'变更 {change_id!r} 状态为 {self._status(change)!r}')
        _minute(at, 'at')
        record = None
        for candidate in self._admins.values():
            if candidate['org'] == change['org'] \
                    and candidate['person'] == change['subject'] \
                    and candidate['account'] == account \
                    and candidate.get('effective', False):
                record = candidate
                break
        if record is None:
            raise MembershipError(
                f'账号 {account!r} 不是接替人 {change["subject"]!r} 在 {change["org"]!r} 的待任账号'
            )
        if record.get('revoked_at') is not None and at >= record['revoked_at']:
            raise RuleError('接替人已被组织正式撤权，不能接受任职')
        if at >= record['proof_until']:
            raise RuleError('接替人的当值核验已过期，不能接受任职')
        granted = record.get('granted_at')
        if granted is not None and at < granted:
            raise RuleError('任职尚未到接受时刻')
        change['accepted_at'] = at
        change['accepted_account'] = account
        change['accepted_admin_id'] = record['id']
        return change

    # ------------------------------------------------------------------
    # 生效
    # ------------------------------------------------------------------
    def activate(self, change_id: str, at: Minute) -> dict:
        """按 ``at`` 时刻的资料复核并让变更生效。"""
        change = self._get_change(change_id)
        if self._status(change) != PENDING:
            raise RuleError(f'变更 {change_id!r} 状态为 {self._status(change)!r}')
        _minute(at, 'at')
        if at < change['at']:
            raise RuleError('生效时刻不能早于登记时刻')
        if change['type'] == RECOVERY:
            self._activate_recovery(change, at)
        else:
            self._activate_normal(change, at)
        return change

    def _resolve_admin_signatures(self, change: dict, at: Minute) -> list[dict]:
        if len(change.get('signatures', [])) < 2:
            raise RuleError('尚需两位相互独立的管理员确认')
        people, accounts, snapshots = set(), set(), []
        for signature in change['signatures']:
            if signature.get('role') != 'admin':
                raise RuleError('普通变更只能由管理员确认')
            record = self._admins.get(signature.get('proof', {}).get('admin_id'))
            if record is None:
                raise RuleError(f'确认人记录 {signature.get("account")!r} 已不可核验')
            view = self._admin_view(record, at)
            if not view.valid:
                raise RuleError(
                    f'确认人 {signature["account"]!r} 生效时已无管理资格：{view.reason}'
                )
            if record['org'] != change['org']:
                raise RuleError('确认人不属于该合作社')
            if record['person'] == change['subject']:
                raise RuleError('变更对象不能为自己的事项提供确认')
            if record['person'] in people or record['account'] in accounts:
                raise RuleError('确认人在生效时已被更正为同一人或同一登录主体，须补办')
            people.add(record['person'])
            accounts.add(record['account'])
            snapshots.append({'record': record, 'signature': signature})
        return snapshots

    def _activate_normal(self, change: dict, at: Minute) -> None:
        org = change['org']
        if self._is_recovery_only(org, at):
            raise RuleError('目录处于只接受恢复的状态，普通变更不能生效')
        self._resolve_admin_signatures(change, at)
        if change['type'] == APPOINT:
            self._activate_appointment(change, at)
        else:
            self._activate_exit(change, at)

    def _accepted(self, change: dict, record: Mapping, at: Minute) -> None:
        if change.get('accepted_at') is None:
            raise RuleError('接替人尚未确认接受任职，不能计入在岗')
        if change['accepted_at'] > at:
            raise RuleError('接受任职时刻晚于生效时刻')
        if at >= record['proof_until']:
            raise RuleError('接替人的当值核验在生效时已过期')
        if record.get('revoked_at') is not None and at >= record['revoked_at']:
            raise RuleError('接替人已被组织正式撤权')
        granted = record.get('granted_at')
        if granted is not None and at < granted:
            raise RuleError('接替人的任命尚未到生效时刻')

    def _appointee_target(self, change: Mapping) -> dict:
        """定位接替人的名册记录；优先使用接受任职时登记的账号。"""
        accepted_id = change.get('accepted_admin_id')
        if accepted_id is not None:
            record = self._admins.get(accepted_id)
            if record is None:
                raise RuleError('接受任职的名册记录已不可核验')
            if record['org'] != change['org'] or record['person'] != change['subject']:
                raise RuleError('接受任职的名册记录与接替人不一致')
            return record
        record = self._appointee_record(change['org'], change['subject'])
        if record is None:
            raise RuleError('接替人在名册中没有待任记录')
        return record

    def _activate_appointment(self, change: dict, at: Minute) -> None:
        record = self._appointee_target(change)
        self._accepted(change, record, at)
        change['status'] = ACTIVE
        change['effective_at'] = at
        change['decided_at'] = at
        if record.get('granted_at') is None:
            record['granted_at'] = at
        record['granted_by'] = [
            signature['account'] for signature in change['signatures']
        ]

    def _activate_exit(self, change: dict, at: Minute) -> None:
        org = change['org']
        on_duty = self.admins_on_duty(org, at)
        if change['subject'] not in {entry['person'] for entry in on_duty}:
            raise RuleError('退出对象在生效时已不是在岗管理员，须补办或撤回')
        remaining = [entry for entry in on_duty if entry['person'] != change['subject']]
        if len(remaining) < 2:
            raise RuleError(
                '退出生效后将不足两位相互独立、核验有效的管理员接手，不能生效'
            )
        change['status'] = ACTIVE
        change['effective_at'] = at
        change['decided_at'] = at

    def _activate_recovery(self, change: dict, at: Minute) -> None:
        org = change['org']
        if not self._is_recovery_only(org, at):
            raise RuleError('目录不在恢复状态，无需办理应急恢复')
        signatures = change.get('signatures', [])
        if not signatures or any(signature.get('role') != 'contact' for signature in signatures):
            raise RuleError('恢复事项只能由外部恢复联系人确认')
        contacts = [signature for signature in signatures if signature.get('role') == 'contact']
        if len(contacts) < 2:
            raise RuleError('尚需两位预先登记的外部恢复联系人确认')
        people = {signature['person'] for signature in contacts}
        accounts = {signature['account'] for signature in contacts}
        if len(people) < 2 or len(accounts) < 2:
            raise RuleError('恢复事项需要两位不同人员、不同登录主体的确认')
        for signature in contacts:
            contact = self._contacts.get(signature.get('proof', {}).get('contact_id'))
            if contact is None:
                raise RuleError(f'恢复联系人 {signature["account"]!r} 已不可核验')
            if contact['org'] != org:
                raise RuleError('恢复联系人属于其他合作社，不能办理本合作社事项')
            view = self._contact_view(contact, at)
            if not view.valid:
                raise RuleError(
                    f'恢复联系人 {signature["account"]!r} 生效时已无资格：{view.reason}'
                )
        record = self._appointee_target(change)
        self._accepted(change, record, at)
        previous_grant = record.get('granted_at')
        change['status'] = ACTIVE
        change['effective_at'] = at
        change['decided_at'] = at
        if record.get('granted_at') is None:
            record['granted_at'] = at
        record['granted_by'] = [
            signature['account'] for signature in change['signatures']
        ]
        if self.admin_count(org, at) < 2:
            # 恢复只覆盖本事项；不足两位时退回，避免半生效。
            change['status'] = PENDING
            for key in ('effective_at', 'decided_at'):
                change.pop(key, None)
            if record.get('granted_at') == at:
                record['granted_at'] = previous_grant
            record.pop('granted_by', None)
            raise RuleError('恢复后仍不足两位在岗管理员，恢复不能生效')
        # 恢复后名册已变；只淘汰按当前资料已办不成的普通待办，其余保留待办。
        for other in list(self._changes.values()):
            if other is change or other['org'] != org:
                continue
            if self._status(other) != PENDING:
                continue
            reason = self._stall_reason(other, at)
            if reason is not None:
                self._close(other, REJECTED, at, f'恢复生效后须按当前名册补办：{reason}')

    # ------------------------------------------------------------------
    # 失效与撤回
    # ------------------------------------------------------------------
    def _close(self, change: dict, status: str, at: Minute, reason: str = '') -> dict:
        _minute(at, 'at')
        change['status'] = status
        change['decided_at'] = at
        change['reason'] = reason
        return change

    def reject(self, change_id: str, at: Minute, reason: str = '') -> dict:
        """把待办变更标记为失效，须按当前资料重新补办。"""
        change = self._get_change(change_id)
        if self._status(change) != PENDING:
            raise RuleError(f'变更 {change_id!r} 状态为 {self._status(change)!r}，不能标记失效')
        return self._close(change, REJECTED, at, reason)

    def withdraw(self, change_id: str, at: Minute, reason: str = '') -> dict:
        change = self._get_change(change_id)
        if self._status(change) != PENDING:
            raise RuleError(f'变更 {change_id!r} 状态为 {self._status(change)!r}，不能撤回')
        return self._close(change, WITHDRAWN, at, reason)

    def refresh(self, at: Minute | None = None) -> list[dict]:
        """把当前资料下已不可能生效的待办标记失效，返回被标记的变更。"""
        moment = self.current_minute if at is None else at
        rejected = []
        for change in list(self._changes.values()):
            if self._status(change) != PENDING:
                continue
            reason = self._stall_reason(change, moment)
            if reason is not None:
                rejected.append(self.reject(change['id'], moment, reason))
        return rejected

    def _stall_reason(self, change: Mapping, at: Minute) -> str | None:
        org = change['org']
        if change['type'] == RECOVERY:
            if not self._is_recovery_only(org, at):
                return '已不处于恢复状态'
            record = self._appointee_record(org, change['subject'])
            if record is None:
                return '接替人记录已不存在'
            view = self._admin_view(record, at)
            if not view.valid and view.reason not in (
                    '待审批的接替尚未生效', '任命尚未办理', '任命尚未到生效时刻'):
                return f'接替人已不能任职：{view.reason}'
            return None
        if self._is_recovery_only(org, at):
            return '目录已进入只接受恢复的状态'
        if change['type'] == APPOINT:
            record = self._appointee_record(org, change['subject'])
            if record is None:
                return '接替人记录已不存在'
            view = self._admin_view(record, at)
            if not view.valid and view.reason not in (
                    '待审批的接替尚未生效', '任命尚未办理', '任命尚未到生效时刻'):
                return f'接替人已不能任职：{view.reason}'
        else:
            if change['subject'] not in {
                    entry['person'] for entry in self.admins_on_duty(org, at)}:
                return '退出对象已不是在岗管理员'
        for signature in change.get('signatures', []):
            record = self._admins.get(signature.get('proof', {}).get('admin_id'))
            if record is None:
                return '确认人已不可核验'
            view = self._admin_view(record, at)
            if not view.valid:
                return f'确认人 {signature["account"]!r} 已无资格：{view.reason}'
        return None

    # ------------------------------------------------------------------
    # 查询与交接摘要
    # ------------------------------------------------------------------
    def changes(self, org: str | None = None, status: str | None = None) -> list[dict]:
        result = []
        for change in sorted(self._changes.values(), key=lambda item: (item['at'], item['id'])):
            if org is not None and change['org'] != org:
                continue
            if status is not None and self._status(change) != status:
                continue
            result.append(copy.deepcopy(change))
        return result

    def pending(self, org: str) -> list[dict]:
        """尚未办完的变更：等待确认、等待接受或等待生效。"""
        return self.changes(org, PENDING)

    def awaiting_other_confirmer(self, org: str) -> list[dict]:
        """已有一位确认人、仍等待另一位独立确认人的待办。"""
        return [
            change for change in self.changes(org, PENDING)
            if len(change.get('signatures', [])) == 1
        ]

    def needs_rework(self, org: str, at: Minute | None = None) -> list[dict]:
        """尚未失效但按当前资料已办不成的待办，应补办。"""
        moment = self.current_minute if at is None else at
        return [
            change for change in self.changes(org, PENDING)
            if self._stall_reason(change, moment) is not None
        ]

    def invalid(self, org: str | None = None) -> list[dict]:
        """已正式失效、必须补办的变更。"""
        return self.changes(org, REJECTED)

    def handoff(self, org: str, at: Minute | None = None) -> dict:
        """给下一位管理员的工作摘要。"""
        moment = self.current_minute if at is None else at
        return {
            'org': org,
            'minute': moment,
            'mode': self.mode(org, moment),
            'admins': self.admins_on_duty(org, moment),
            'pending': self.pending(org),
            'awaiting_other_confirmer': self.awaiting_other_confirmer(org),
            'needs_rework': self.needs_rework(org, moment),
            'invalid': self.invalid(org),
            'recovery_contacts': [
                {
                    'person': contact['person'],
                    'account': _account(contact),
                    'valid': self._contact_view(contact, moment).valid,
                }
                for contact in sorted(self._contacts.values(), key=lambda item: item['id'])
                if contact['org'] == org
            ],
        }

    # ------------------------------------------------------------------
    # 导出
    # ------------------------------------------------------------------
    def to_records(self) -> dict[str, list[dict]]:
        return {
            'admins': copy.deepcopy(list(self._admins.values())),
            'changes': copy.deepcopy(list(self._changes.values())),
            'contacts': copy.deepcopy(list(self._contacts.values())),
        }

    def save(self, records_dir) -> None:
        directory = Path(records_dir)
        for name, records in self.to_records().items():
            (directory / f'{name}.json').write_text(
                json.dumps(records, ensure_ascii=False, indent=2) + '\n',
                encoding='utf-8',
            )
