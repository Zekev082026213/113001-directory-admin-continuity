"""办理合作社身份目录的管理员接替、退出与应急恢复。

资料默认读写 ``records/``。每次办理后可运行 ``handoff`` 查看下一位管理员
需要接手的事项；``refresh`` 会按当前资料把不可能办成的待办标记为失效。

选项写在子命令之前（argparse 的全局选项约定）::

    python3 manage.py --org co-op-a handoff
    python3 manage.py --org co-op-a --at 45 submit-appoint p4
    python3 manage.py --org co-op-a --at 46 confirm appoint-co-op-a-p4-45 p2-a
    python3 manage.py --org co-op-a --at 48 accept appoint-co-op-a-p4-45 p4-a
    python3 manage.py --org co-op-a --at 48 activate appoint-co-op-a-p4-45
"""

import argparse
import json
from pathlib import Path

from coop_directory import Directory, DirectoryError

MINUTE_COMMANDS = {
    'submit-appoint', 'submit-exit', 'submit-recovery', 'confirm', 'accept',
    'activate', 'revoke', 'reject', 'withdraw',
}
READ_ONLY = {'handoff', 'changes', 'admins', 'refresh'}


def build_parser():
    parser = argparse.ArgumentParser(description='合作社身份目录的管理员接替办理')
    parser.add_argument('--directory', type=Path,
                        default=Path(__file__).parent / 'records')
    parser.add_argument('--org', required=True, help='合作社编号')
    parser.add_argument('--at', type=int, help='业务时钟分钟（办理类命令必填）')
    parser.add_argument('--dry-run', action='store_true', help='只显示结果，不写回资料')
    commands = parser.add_subparsers(dest='command', required=True)

    appoint = commands.add_parser('submit-appoint', help='提交普通接替')
    appoint.add_argument('subject')

    exit_action = commands.add_parser('submit-exit', help='登记管理员辞任')
    exit_action.add_argument('subject')

    recovery = commands.add_parser('submit-recovery', help='提交应急恢复接替')
    recovery.add_argument('subject')

    confirm = commands.add_parser('confirm', help='确认一项待办变更')
    confirm.add_argument('change_id')
    confirm.add_argument('account')

    accept = commands.add_parser('accept', help='接替人确认接受任职')
    accept.add_argument('change_id')
    accept.add_argument('account')

    activate = commands.add_parser('activate', help='复核并让变更生效')
    activate.add_argument('change_id')

    revoke = commands.add_parser('revoke', help='登记组织撤权或突然失联')
    revoke.add_argument('person')
    revoke.add_argument('--reason', default='revoked')

    reject = commands.add_parser('reject', help='把待办标记为失效、须补办')
    reject.add_argument('change_id')
    reject.add_argument('--reason', default='')

    withdraw = commands.add_parser('withdraw', help='撤回待办')
    withdraw.add_argument('change_id')
    withdraw.add_argument('--reason', default='')

    commands.add_parser('refresh', help='按当前资料淘汰办不成的待办')
    commands.add_parser('handoff', help='输出交接摘要')
    commands.add_parser('changes', help='列出该合作社全部变更')
    commands.add_parser('admins', help='列出在岗管理员')
    return parser


def dispatch(directory, options):
    org = options.org
    if options.command == 'handoff':
        return directory.handoff(org)
    if options.command == 'changes':
        return directory.changes(org)
    if options.command == 'admins':
        return directory.admins_on_duty(org)
    if options.command == 'refresh':
        return directory.refresh(directory.current_minute if options.at is None
                                 else options.at)
    if options.command == 'submit-appoint':
        return directory.submit_appoint(org, options.subject, options.at)
    if options.command == 'submit-exit':
        return directory.submit_exit(org, options.subject, options.at)
    if options.command == 'submit-recovery':
        return directory.submit_recovery(org, options.subject, options.at)
    if options.command == 'confirm':
        return directory.confirm(options.change_id, options.account, options.at)
    if options.command == 'accept':
        return directory.accept(options.change_id, options.account, options.at)
    if options.command == 'activate':
        return directory.activate(options.change_id, options.at)
    if options.command == 'revoke':
        directory.record_revocation(org, options.person, options.at, options.reason)
        return directory.handoff(org)
    if options.command == 'reject':
        return directory.reject(options.change_id, options.at, options.reason)
    if options.command == 'withdraw':
        return directory.withdraw(options.change_id, options.at, options.reason)
    raise DirectoryError(f'未知命令 {options.command!r}')


def main(argv=None):
    parser = build_parser()
    options = parser.parse_args(argv)
    if options.command in MINUTE_COMMANDS and options.at is None:
        parser.error(f'{options.command} 需要 --at')
    try:
        directory = Directory.from_files(options.directory)
        result = dispatch(directory, options)
        if not options.dry_run and options.command not in READ_ONLY:
            directory.save(options.directory)
    except (DirectoryError, OSError) as error:
        parser.exit(2, f'{error}\n')
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
