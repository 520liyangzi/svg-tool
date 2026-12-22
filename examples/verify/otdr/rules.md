# OTDR 双行图验收规则（已审）

本例使用虚构数据，仅核对本次探测的两张明细表。

1. 上排为下行，箭头从 BBP 指向 RRU。下排为上行，箭头从 RRU 指向 BBP。两排共用左端 BBP 和右端 RRU，各画一个连接器。
2. 表中距离从发端累计。相邻节点的距离差为光纤段长，单位为 m。两排都从左至右按 BBP 到 RRU 的顺序标注段长。
3. 每条故障类型非“正常”的记录在对应方向和节点上各有一个故障标记。每个标记绑定一个 `messageTip` 和一个 `toggle`，提示文字与故障类型一致。提示的 `id` 与切换的 `toggleDesc.filterValue` 相同，下行以 `down_` 开头，上行以 `up_` 开头。
4. 所有故障点的 `messageTipDesc.defaultShow` 和 `toggleDesc.defaultActive` 均须为布尔值 `false`。
