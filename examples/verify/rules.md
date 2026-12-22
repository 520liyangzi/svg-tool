# 双端口链路 · 已审核演示规则

仅用于本合成场景。输入任选 JSON 或 MML。MML 的 DEMO PORTS、DEMO LINK 分别对应 ports、link，返回码 0 表示成功，YES / NO 表示真 / 假，-- 表示空值。坐标均为根 SVG 用户坐标。损耗保留两位小数。

| 编号 | 条件 | 预期结果 |
|---|---|---|
| R01 | 整图 | 每个 ports.id 对应一个业务端口，以 data-instance-id 关联，不得遗漏或新增。同一端口的不同状态只计一次。 |
| R02 | selectable | 为真时，端口 g 直接包含 static、active 两个子组，分别有一个 port、port_selected 图元。为假时仅有一个 port 图元，无事件。 |
| R03 | link 两端 | source、target 图元的左上角分别为 (40,32)、(314,32)，大小均为 46×46。两种状态位置相同。 |
| R04 | 文字 | 两端各显示一次 label，锚点为端口水平中心、Y=102。另在 (200,40) 仅显示一次 `{mergedLossDb} dB`。 |
| R05 | link | 仅一条连线，data-source 和 data-target 对应两端 ID，起点为源端右边中点，终点为目标端左边中点。 |
| R06 | selectable 为真 | 在端口 g 上绑定一个 toggle，groupId 和 toggleDesc.filterValue 均等于端口 id。 |
| R07 | selectable 为真且 pointLossDb 有值 | 在端口 g 上绑定一个 messageTip，id 等于端口 id，messageTipDesc.text 为 `单点损耗 {pointLossDb} dB`。 |
