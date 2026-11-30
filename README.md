# 合作社身份目录的管理员接替与应急恢复

`records/` 中的资料供线下核对。人员、地点、设备和材料均为合成代号。每份 JSON 是对象数组，`id` 在文件内唯一。时间使用同一业务时钟的相对分钟。班次、证明或任命的结束时刻不计入有效时段。资料中没有标注结束时间的任职或限期表示尚未登记结束。

- `admins.json` 存放名册和当值核验。
- `changes.json` 存放接替与退出申请。
- `contacts.json` 存放外部恢复联系人事先登记。

采用 Python 3.11.2 标准库。可以在项目目录运行：

```sh
python3 -m unittest -v
python3 inspect_records.py
```

查看单个来源可用 `--source`，切换一组资料目录可用 `--directory`。这个入口仅核对已经提供的记录编号。

## 办理入口

`manage.py` 在 `records/` 上办理接替、确认、退出与应急恢复。全局选项写在子命令之前：

```sh
python3 manage.py --org co-op-a handoff
python3 manage.py --org co-op-a --at 45 submit-appoint p4
python3 manage.py --org co-op-a --at 46 confirm appoint-co-op-a-p4-45 p2-a
python3 manage.py --org co-op-a --at 47 confirm appoint-co-op-a-p4-45 p3-a
python3 manage.py --org co-op-a --at 48 accept appoint-co-op-a-p4-45 p4-a
python3 manage.py --org co-op-a --at 48 activate appoint-co-op-a-p4-45
```

`refresh` 按当前资料把不可能办成的待办标记为失效；`reject`/`withdraw` 可手动标记失效或撤回；`revoke` 登记组织撤权或突然失联。所有命令都支持 `--dry-run`。

## 资料字段

名册（`admins.json`）：

| 字段 | 含义 |
| --- | --- |
| `org` / `person` / `account` | 合作社、人员、登录主体。同一人的多个账号只算一位管理员。 |
| `effective` | 记录是否有效。 |
| `proof_until` | 当值核验截止；截止时刻起即失效。 |
| `granted_at` | 任命生效时刻。`null` 表示待任，**不计入在岗**；字段缺省表示早已在任。 |
| `revoked_at` / `revoked_reason` | 组织撤权或失联登记，自该时刻立即失去管理资格。 |

变更（`changes.json`）：`type` 为 `appoint`/`exit`/`recovery`；`at` 为登记时刻；`status` 为 `pending`/`active`/`rejected`/`withdrawn`；`signatures` 保存每次确认的账号、人员、时刻与核验快照；`accepted_at` 是接替人接受任职的时刻。

联系人（`contacts.json`）：`account`（缺省用 `id`）、`from_minute`、`until`、`revoked_at`。

## 规则

1. **双人独立确认**：普通接替和退出需要两位不同人员、不同登录主体的在岗管理员确认。同一人的别名账号不能算两位；任何人都不能为自己的晋升确认。确认时记下核验快照，生效时再按当时资料复核，核验过期即不能生效。
2. **接替人生效才算在岗**：接替人须确认接受任职，变更生效后才计入在岗。待审批的接替不能用来确认其他变更。
3. **退出必须留得下接手人**：退出生效时复核，办理后同一合作社仍须有至少两位相互独立、核验有效的管理员。两人分别看名单都觉得可行、合在一起却无人接手的情形会被拦住。
4. **正式撤权立即生效**：组织撤权或突然失联后立即失去管理操作资格，即使人数低于两位。普通成员仍可登录，但目录进入 `recovery-only`，只接受应急恢复。
5. **应急恢复**：由该合作社两位预先登记、仍在资格期内的外部恢复联系人分别确认接替人；确认人须是不同人员、不同登录主体，管理员签名不适用。恢复资格只覆盖这一恢复事项。接替人接受且在岗人数恢复到两位后才回到正常管理；恢复前未办成的普通待办转入失效，须按当前名册补办。
6. **按生效时资料核验、不重写历史**：名单更正或联系人失去资格时，以操作生效时的资料判断；已经生效的交接结论保留其生效时刻与当时依据，不被后来的更正改写。需要纠正时另立变更。
7. **共用值守人也按合作社分开**：同一人在两个合作社的账号、名册与恢复事项分别核验，`--org` 决定办理哪一本目录。

办理完成后运行 `handoff --org …`：摘要列出当前在岗管理员、运行模式、等待另一位确认人的变更、需要补办的变更以及本合作社可用的恢复联系人。
