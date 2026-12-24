# 批量取证说明

V 为本技能 scripts/verify_svg.py 的绝对路径。TOKEN 为摘要首行的快照编号。只替换为本次输出中的真实编号。文件由 F1、F2 区分，编号在各自图内有效。

## 一个目录，多张图

以下为原始回显模式。已有 cases 和实际响应数组时直接按[案例验收](case-review.md)处理，按实际绘图输入核对 SVG。组装预期不能覆盖响应字段。明确无本次探测才使用 `--no-optpath`。首次指定文件，选口时用 `--detect-time` 传入本次时间并用 `--export-cases` 导出本地组装输入。

用户已说明文件用途时，将文件名或绝对路径传给 `--sfp` 和 `--optpath`。相对路径以验图目录为基准。两份都指定后会跳过回显自动识别，其他文本、日志及 JSON 可以留在原处。继续验图和翻页时只使用对应快照，不再传文件参数。指定文件找不到时说明缺少的文件，不自动替换。只有未指定的输入需要按命令头、表头或文件名识别。

内置 `parse_sfp_mml.py` 支持中英文 DSP SFP 动态信息表，跳过不在位端口。原值只换算一次。可直接传入解析后的 JSON 数组，例如 `[{"cn-sn-rn-port":"0-0-4-0","waveLength":1291,"supportOtdr":true}]`。四段依次是柜、框、槽、端口，波长已为 nm。兼容旧版 port 和 wavelength 字段。禁止根据波长猜测 OTDR 能力。

未指定范围时先加 `--inventory`，一次询问要验的图、BBP 和 RRU。只要清单时不提问。用户明确要求自动选口时可省略该参数，单图且只有一个无冲突的支持口、其余明确不支持时自动进入 RESULT。清单的 P 编号只表示 SFP 端口，F 编号只表示文件。用户提供配对或 BBP 后直接执行，不追问对端。首次已指定范围时将对应参数直接追加到目录命令。下列命令是清单之后的三种独立示例。

```bash
python -B "<S>/scripts/verify_case.py" --resume TOKEN --pair P1 0-200-0-0 F1
python -B "<S>/scripts/verify_case.py" --resume TOKEN --port P1 F1
python -B "<S>/scripts/verify_case.py" --resume TOKEN --pair P1 P4 F2 --pair P3 P5 F1
```

RRU 可不在清单内，直接用用户给的完整端口。RRU 不支持探测、未查询到、没有波长均不影响 BBP 验图。配对行中 `["1291",null]` 表示只核对 BBP 波长，仍检查已指定的 RRU 端口。U-03 的文字要求单独判断。若绘图字段明确为空且规则适用，须有可见的 `"NULL"`，通用 text_placeholder 提醒本身不能判错。两端波长都有时按 BBP → RRU 顺序比对。不要用图上波长补值。只验选中范围，多个支持端口仅选一个时应核图数为 1。相同摘要行可复用，补查时使用当前图号。

### 基线 JSON

首次按用户声明传 `--baseline "<文件>"`。默认候选为同一目录的 `baseline.json`、`基线.json` 和 `otdr_baseline.json`，有多个候选时需明确本次文件。`--no-baseline` 忽略全部候选。不得从 SFP、探测结果或 SVG 判断是否有基线。清单只记录路径和文件状态，续验时复用，基线变更后重新执行目录命令。

选定范围后，`otdr_baseline_chain.py` 按 `LineInfo` 顺序选择首段，按 MUX ID 匹配后两段，最多三段。每跳保留光纤长度，仅在同一段相邻两跳间插入 CONNECTOR。结果为共享的 `BASELINE` 行，节点字段仅有 `type` 与 `length`。长链按 `start` 和 `total` 还原。`hasBaseline` 为 true、false、null 时依次代表链路可用、无基线、不可判定。首末端未按 Java 板位条件过滤，多个候选时保留脚本提示。缺少长度字段时按原脚本填 0 并提示，第三段终止值异常时提示末端待确认。指定基线文件缺失时保留 null 和原因，核对其他独立条款。分支和比对方式以已审规则为准，基线节点不能证明 SFP 波长组选中与否。

### MUX 选组

一次目录验图在配对表后为每个目标输出一行 MUX。由所选端口的 SFP 波长决定，独立于图中标签、探测命令回显和其他图。按 files 中的图号和 bbp、rru 端口对应。没有唯一图号时保留该目标的波长预期，不能自行分配图。

```text
MUX {"files":["F1"],"bbp":"0-0-4-0","rru":"0-200-0-0","bbpNm":"1291","rruNm":null,"hasMux":true,"type":"TYPE_THREE","pairs":["1271-1331","1291-1351","1311-1371"],"source":"WAVE_LENGTH_MAP","matchRruNm":"1351"}
```

- `source=pair` 表示已知双端。20 nm 候选 TYPE_ONE、TYPE_TWO，60 nm 候选 TYPE_THREE、TYPE_FOUR。必须正向或反向命中组内的一对。实测不匹配时不再兜底。
- 缺 RRU 波长时脚本按 WAVE_LENGTH_MAP 顺序取第一条匹配，不能统一优先 60 nm。上例的 1351 只参与选组。核对 RRU 端口、波长和 NULL 文字时仍以实际已知数据为准。
- 按 `hasMux` 核对输入侧波长选组。已有实际响应时绘图阶段按响应中对应的 `mux` 和已审绘图规则选分支。true 时 `pairs` 表示所选型号支持的完整三对波长，不代表要画三个 MUX。false 表示未匹配，null 表示 BBP 波长缺失或波长冲突、非法，不能按无 MUX 判定。仅无目录结果且用户直接提供波长时，可用 `python -B "<S>/scripts/determine_mux.py" 1271 1291 --json` 单独选组，缺 RRU 则省略第二个波长。
- 即使已知合分波器型号，也只按审核规则确定哪些图元、布局、文字和事件应出现。

同一张图可同时出现“合分波器或连接器”和“连接器”。先用本次选择的端口、可用波长和已审核规则定位适用节点，再逐个核对完整名称，不能做子串匹配或整图替换。“名称待确认”时按需合并查 `--only nodes,texts --fields kind,captionId,captionRefs,text,hidden`。图标名称、合分波器上的数字和隐藏文字均不能证明显示名称。

例如 SFP 唯一候选 0-0-4-0，OPTPATH 表中是 0-0-1-0。保留两者、行号和选口依据。若工具注明“未绑定”，先验图面和端口，链路归属待确认。用户明确指定目标或确认跨口共用后按选定范围复用同一结果，报告仍写明端口差异。命令回显不限制范围。无显式端口时只写选择依据，不声称探测表已证实配对。

## 哪条命令接哪个编号

进入脚本目录后按下表调用，替换 TOKEN 或 CURSOR 为真实值。每次只用当前阶段的编号。目录每页最多 3800 字节。

| 当前输出 | 继续方式 |
|---|---|
| INVENTORY 或 RESULT，PAGE 1/2 | `python -B verify_case.py --page TOKEN 2`，按 NEXT 到末页，不带目录或 --resume |
| 清单已读完且用户给出选口 | `python -B verify_case.py --resume TOKEN --port P1 F1`，记下新的 RESULT 快照 |
| RESULT 或单图 SNAPSHOT，需要证据 | `python -B verify_svg.py --details TOKEN EV005 --only events --fields owner,host.semantic --max-bytes 3800` |
| 明细给出字符串 next | `python -B verify_svg.py --next CURSOR` |
| 明细给出数字 next | 原明细查询末尾加 `--page 2`，替换成实际页码，不再加 TOKEN |

翻页时保留原图号。目录长行以 `ROW 行号 BYTE 起点/总字节数` 开头，去掉前缀后按偏移无缝拼接内容。目录的 PAGE 与单图摘要的 PARTIAL 分开处理。

## 按规则选字段

先用摘要验证。只合并证据不足的对象，使用 `--only` 限定分类、`--fields` 选最终字段。多个对象同类同字段合成一条命令。每张图内编号独立，多图必须给每个编号加图号，如 `F1:EV003 F2:EV003`。EV 编号由解析顺序决定，不能假定 EV003 总是某类按钮。字段从每行根对象出发，`owner`、`tables`、`host` 在根上，事件原始结构从 `data.` 下钻。不清楚结构时一次批量查 `--paths`，它只列实际字段路径，不输出值。

| 需要核对 | 对象与分类 | 可选字段，按规则取子集 |
|---|---|---|
| 根画布和背景 | ROOT，canvas | `width,height,viewBox,style` |
| 事件类型、绑定和顺序 | EV 或 N，events | `type,owner,key,index,data.groupId` |
| 按钮动作和禁用状态 | EV，events | `data.buttonDesc.action.type,data.buttonDesc.disable,data.buttonDesc.buttonDesc.disable` |
| 气泡和切换开关 | EV，events | `switch` 是摘要 S0/S1/A0/A1 等简写。需原值时选对应的 defaultShow 或 defaultActive |
| 坏事件归属 | EV，events | `owner,host.layer,host.semantic,host.source,host.sourceUid,host.ancestor,host.nodes` |
| 告警关联 | C，checks | `code,event,owner,path` |
| 表索引 | EV，events | `tables` 含相对 data 的 path 和行数 rows |
| 分组内文字 | G，texts | `text,hidden,layer,group_uid` |
| 气泡内容和图标 | EV，events | `data.messageTipDesc.text,data.messageTipDesc.icon.data-icon` |
| 提示与切换联动 | N，events | `data.id,data.toggleDesc.filterValue,data.messageTipDesc.defaultShow,data.toggleDesc.defaultActive` |
| 弹窗表位置与状态 | D，diagnostics | `direction,rows[].position,rows[].status` |
| 图元和坐标 | E 或 N，icons | `dataIcon,templateSource,bbox` |
| 连接端点和箭头 | L，links | `start,end,attrs.marker-start,attrs.marker-end` |
| 分组关系 | G，groups | `group.label,group.parent` |

```bash
python -B "<V>" --details TOKEN F1:EV003 F2:EV003 --only events --paths --max-bytes 3800
python -B "<V>" --details TOKEN F1:EV003 F2:EV003 --only events --fields owner,data.buttonDesc.action.type,disable --max-bytes 3800
python -B "<V>" --details TOKEN EV005 --only events --fields owner,host.semantic,host.source,host.ancestor,host.layer,host.nodes --max-bytes 3800
python -B "<V>" --details TOKEN G010 --only texts --fields text,group_uid,layer,hidden --max-bytes 3800
python -B "<V>" --details TOKEN D01 D02 --only diagnostics --fields "direction,rows[].position,rows[].status" --max-bytes 3800
```

- 事件可用 `disable` 同查两种嵌套位置，`text` 同查 data 本身、messageTipDesc 和两种 buttonDesc 的 text。返回真实字段路径。两处值不同须列明，不替工具任选。表路径如 `buttonDesc.action.dialogDesc.content[0].data`，取状态列用 `data.buttonDesc.action.dialogDesc.content[0].data.data[].status`。字段名以本次 --paths 结果为准。
- G010 单独作选择器时，`--only texts,icons` 限定该组子树。把 `texts` 作为位置参数会并入全图文字。分层行中同一端口在不同状态层重复时只计一个端点。B/U 可按 G 组、T 编号、原层显隐和明确的端点图标核对，禁止凭接近位置拼接端口。
- 坏事件先按 C → EV → owner 定位实际 XML 宿主。`host.semantic` 是标识或子树标签，须结合来源 source、sourceUid 和已审映射判断，ancestor 只说明层级。必要时用 host.icons、host.texts、host.titles 补证，omitted 表示预览省略了同类项，可按组查剩余 UID。buttonTitle 是按钮声明，不能代替宿主证据。未知时保留 UID 和路径。
- N 关联对应图元、文字、路径和节点级事件。全局按钮直接用 EV 编号。无法确定编号时才按分类查必要字段，例如 `events --only events --fields type,owner,key` 获取索引。禁止拉取整个 `data`、弹窗对象或所有明细。没有 D 编号时先查按钮的 `tables` 拿表路径和行数，再按实际路径取列。
- 分类有 canvas、nodes、icons、texts、links、shapes、events、groups、checks、diagnostics。多个分类或字段用逗号隔开。数组可用 `rows.0.status` 查首行，或 `"rows[].status,rows[].loss"` 只取这两列，结果中的 rows 保留原行序。缺失字段省略，显式 null 和 false 保留。内嵌图只保留签名及可提取信息。diagnostics 是图上内容，不能补业务预期。

## 自动处理补查分页

1. `--max-bytes 3800` 是单页上限。小结果仍按图号、分类、编号返回。大结果第一页就包含证据，绝不因超限放弃。按 `page`、`pages` 检查连续性，逐页核对并记录异常，不把已核过的长文本反复带入上下文。
2. `next` 为字符串时，立即运行 `python -B "<V>" --next CURSOR`，用本页返回的字符串替换 CURSOR。每次只传最新游标，不再传文件、字段或预算。续页直接读取已筛选的一批，不重新解析图。数字 next 表示禁用缓存或分页缓存不可写，保持同一查询和预算，用 `--page N` 取该页。自动循环至末页，不能要求用户手动翻页。
3. 每个 items 项的 path 依次定位图号、分类、UID 或更深层字段。将 value 合并至该位置，不能覆盖同一对象前批的其他字段。path 中的数字是数组下标，含点的字段名按原名保留。带 start 的文本按字符偏移拼接，数组按行偏移合并，均从 0 开始。极长键名触发 `encoding=json` 时，按 start 合并文本后再解析为 JSON。
4. 末页应当 `page=pages`、`complete=true`、`next=null`。只在已收齐所需证据后做最终判断。宿主折叠或截断时保留相同快照，缩小字段或单页上限后重取，最低 512 字节。快照失效须按原范围重新提取，不能混用两次结果。仅报告仍然缺失的具体证据或实际读取错误。

## 兼容处理

若明细只有 PARTIAL 且没有 items，该次没有取得证据。先看同一路径 `python -B "<V>" --help` 是否列出 `--next` 和 `--paths`，核对安装目录。能用当前版本时始终用同一套脚本和快照。仅旧版本可用时，去掉误选的整表，按字段、编号集合和数组下标分批缩小查询，取齐再判。单字段仍超限须写明受阻项。不得把无数据当通过。升级后以新版本重新生成一次快照。

## 范围和快照

- 用户明确指定分组时首轮加 `--group G006` 或完整路径。整图需覆盖所有适用层和组外内容。父组统计已含下级，不重复累加。补查不能改变原范围。
- 源文件标识、SVG 证据、目录摘要和已选字段的分页仅在本地临时目录保存，补查沿用原快照 30 分钟有效期。输入变化后旧游标失效。
- 禁止临时文件时首轮加 `--no-cache`。确需补查时保持原输入及分组，用 `--select N02,N05,EV003` 合并编号，仍要指定分类、字段和每页上限。目录模式无快照时按原目录及指定端口复查。禁止逐节点重跑。
