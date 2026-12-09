# 计票规则与结论校验

## 职责

计票规则以纯函数形式维护在 `src/agent/agent_service.py` 中，不读写数据库、不调用模型、不读取环境变量。它保证同一组票永远得到同一结论，模型文字不能改写结论。

## 常量

```python
VOTE_OPTIONS = ("通过", "有条件通过", "不通过")
REASON_LABELS = frozenset(VOTE_OPTIONS)
REVIEWER_KEYS = ["product", "architect", "tester", "ux"]
VOTES_MARKER = "<!--VOTES_JSON-->"
REPORT_SECTIONS = ("评审概述", "主要风险清单", "优化建议清单", "投票汇总")
```

## `validate_votes(payload)`

输入主席输出的投票字典，返回规范化列表 `[{agent, agent_name, vote, reason}]`。校验规则：

1. `payload` 必须是字典，且含 `votes` 列表；
2. `votes` 必须恰好 4 项；
3. 每项必须是字典，含 `agent` / `vote` / `reason`；
4. `agent` 必须属于 `REVIEWER_KEYS`，不得重复；
5. `vote` 去除首尾空白后必须属于 `VOTE_OPTIONS`；
6. `reason` 去除首尾空白后非空，且不能恰好等于任一投票标签；
7. 返回顺序必须严格等于 `REVIEWER_KEYS`，乱序直接拒绝，不做静默排序。

任一失败抛 `RuntimeError`，信息为中文并指出具体问题。函数不修改入参。

## 投票语义

- `通过`：该专家没有阻断项，剩余问题均为建议项或可后续优化；
- `有条件通过`：该专家提出必须在开发前或上线前闭环的条件，但没有导致需求无法成立的根本性阻断；
- `不通过`：该专家提出至少一个阻断项，导致无法开发、无法验收或存在不可接受的风险。

建议项、补充测试用例、性能基线、实现或发布流程优化不得作为不通过或有条件通过的理由。该语义由提示词与主席投票约束保证，`compute_verdict` 仍只读取 `vote` 字段。

## `compute_verdict(votes)`

只读取每张票的 `vote` 字段：

| 条件 | 结论 |
| --- | --- |
| 不通过票 ≥ 2 | `不通过` |
| 不通过票 < 2，且存在至少 1 票有条件通过 | `有条件通过` |
| 其余情况（4 票均为通过） | `通过` |

- 必须恰好 4 张票，否则抛 `RuntimeError`；
- `vote` 非法时抛 `RuntimeError`；
- 不读取 `reason`、报告正文或任何模型文字；
- 不修改入参。

## `append_conclusion(report, votes, verdict)`

在报告末尾追加第五段：

```markdown
## 评审最终结论

最终结论：<verdict>

- 计票结果：通过 X 票，有条件通过 Y 票，不通过 Z 票。
- 程序计算依据：……
- 待确认事项：……
- 下一步行动：……
```

追加前会移除模型可能自行输出的“最终结论：”行，确保结论只由程序写入。

## 关键组合

| 票型 | 结论 |
| --- | --- |
| 4 通过 | 通过 |
| 1 有条件 + 3 通过 | 有条件通过 |
| 4 有条件 | 有条件通过 |
| 2 不通过 + 2 通过 | 不通过 |
| 3 不通过 + 1 通过 | 不通过 |
| 1 不通过 + 1 有条件 + 2 通过 | 有条件通过 |
| 2 不通过 + 2 有条件 | 不通过 |

`tests/backend/test_voting.py` 穷举 4 张票在三种取值下的 81 种组合，逐项与独立期望比对，并验证 `validate_votes → compute_verdict` 往返稳定。

## 相关文档

- 需求：[PRD §4.3 阶段 3-4、§4.5](../../PROJECT_PRD_V1.md)
- 实施计划：[计票规则-plan.md](../../design/plans/计票规则-plan.md)
