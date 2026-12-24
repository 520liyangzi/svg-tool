# 供内网 CodeAgent 使用

按审核过的规则验收时，直接遵循 [topology-verify](skills/topology-verify/SKILL.md)。

## OTDR 验收提示词

**批量盲测，已有本地自检用例**

```text
批量验证 <用例目录> 中全部 cases，只验数据组装，使用 <审核过的组装知识库>。
我已完成自检。cases.json 是输入，实际响应请按 name 关联，独立验收前不要看自检答案。
一次建立规则编号清单。每批最多 10 例，按可用名额并发，工作者复用规则连续处理多批。
同类条件批量对比，保留逐例字段证据，异常再查明细。按案例和规则补齐漏验，不抽样。
全部交卷后再用 expectations.json 对照预期错误规则，分别列命中、漏检和预期外差错。
只给一份汇总和本地 report.md、report.json，保留正确项和错误项。中断后从待办继续。
```

如需同时核对实际 SVG，将“只验数据组装”改为“同时按绘图知识库验图”。没有答案文件时省略对照步骤。实际文件约定与命令见[批量回归](skills/topology-verify/references/batch-review.md)。

**完整验收，原始 MML 起步**

```text
请验证 <本地目录>。sfp.txt 是 DSP SFP，optpath.txt 是本次 DSP OPTPATHQUALITYDET，
baseline.json 是基线，detectTime 为 <本次探测时间>。
先列 SFP 的端口、OTDR 能力、波长和图号，让我选 BBP、RRU 与待验图。已指定的不用再问。
把选中输入导出为 cases.json。<响应文件> 是本次实际数据组装输出，对应 <SVG 文件>。
按 <数据组装知识库> 逐项对照每个 case 与实际响应数组。
再以实际响应为绘图输入，按 <绘图知识库> 核对 SVG。上游差异和绘制错误分开记录。
给我一份按案例分节的本地报告，附两份原始 MML、基线、cases.json、实际响应数组和 SVG。
分别列出正确项、错误项、待确认和不适用项，写清规则、预期、实际和证据位置。
```

**只看组装，已有 cases**

```text
只验证数据组装。输入是 cases.json，按 name 对应同名目录下的 response.json。
使用我审核过的数据组装知识库。每个 case 对应整份实际响应数组，
按 probeType 分方向并保留原始下标，不能按响应数组的顺序分配案例。
按案例附输入和实际输出，列出正确项、错误项、待确认项和不适用项及字段证据。
```

按本次材料替换文件名。可写明“无基线”“本次没有探测回显”或“只选 BBP”。若各例使用相同端口与时间，请按文件或 case 名明确对应关系。详见[案例和报告格式](skills/topology-verify/references/case-review.md)。

## 单次 OTDR 验收并行分工

完整验图按[并行分工](skills/topology-verify/references/parallel-review.md)执行。主任务只解析一次，按案例用已审知识库核对组装。绘图组以实际响应为依据。拿到验图结果快照后，同一轮调用宿主的子代理工具，按 P/C/L、F/N/M、B/U/T、E 四组并发验证。每组负责全部选中图，仅加载自己的规则正文、预期和摘要片段。不要先等第一组完成再派下一组。名额少时主任务同步承担余下规则，无法并发时按相同分组顺序核对。子任务不要再启动子代理。

单份长 Markdown 可用 `python -B skills/topology-verify/scripts/review_plan.py --kb "<规则.md>" --slots 3` 索引本组行号，实际子代理数按宿主能力填写。命令只生成计划。EX 仅作示例，Q 单列待确认，未定义章节不参与验收。最终检查缺项、重复及判定与证据冲突，只补查相关项。

## 输入与补查

已有 cases 和响应时跳过回显入口。用户指定回显文件时，直接运行 `python -B skills/topology-verify/scripts/verify_case.py "<目录>" --sfp "<SFP 文件>" --optpath "<光路探测文件>"`，不要再猜文件类型。未指定的输入可省略对应参数，交给脚本自动识别。命令已内置中英文 DSP SFP 解析。仅从结果清单取端口、OTDR 能力和波长（nm），不重复换算。

- 选口时追加 `--detect-time "2026-03-21 19:36:43" --export-cases "<新报告目录>/cases.json"`，时间换成本次值。仅在确认无探测结果时用 `--no-optpath` 替代 `--optpath 文件`。实际响应数组和 SVG 原件关联到本次报告。缺少实测输出时不得用预期冒充。
- 有基线 JSON 时，首次目录命令加 `--baseline "<文件>"`。默认识别 `baseline.json`、`基线.json` 或 `otdr_baseline.json`。明确无基线时加 `--no-baseline`。选口后结果中的 `BASELINE` 只解析一次，长链按 `start` 拼到 `total`。一批图共用一份基线，不同基线分批验。单图独立模式可运行 `python -B skills/topology-verify/scripts/otdr_baseline_chain.py "<文件>" --report`。
- 根据 `hasBaseline` 选择有基线或无基线的已审规则。null 时仅相关判断待确认，列明原因。并行组共享状态和必要的 `chain[i].type`、`length`、提示。`baselineLines` 可定位基线章节，按条款归属分派。基线中的 MUX 节点与按波长得出的 `hasMux` 独立。禁止根据其中一项补另一项。
- 用户已给配对就在首次命令追加 `--pair 0-0-4-0 0-200-0-0`，多对可重复该参数。只给 BBP 时用 `--port 0-0-4-0`。两种参数都可以追加图号。
- 未指定验图端口时首次加 `--inventory`，展示 SFP 端口和图号，一次询问选哪张图、哪个 BBP 和 RRU。可只选 BBP，不猜对端。只要清单时不提问。用户要求自动选唯一支持口时可省略 `--inventory`。用户随后指定时用 `verify_case.py --resume TOKEN --pair P1 0-200-0-0 F1` 继续。RRU 可直接用清单以外的完整地址。
- 选口后脚本按目标输出 `MUX` 行。主任务把每张图对应的行交给并行组。按组装知识库检查 `hasMux` 及响应中的 `mux`，绘图时以实际传入的 `mux` 为准。值为 null 时仅标明依赖项待确认。保留型号、三对波长和来源。`source=WAVE_LENGTH_MAP` 的 `matchRruNm` 是单端补值，只用于选组，不得覆盖实测值或作为 RRU 标签。不从 SVG 反推 MUX，不按共用链路复制 MUX。
- 两种阶段都按 NEXT 自动翻页，单独用 `verify_case.py --page TOKEN 2`，不能加 --resume。注明探测端口来源。自动选口遇表格或 JSON 端口冲突，仅查独立规则，不套用未绑定的探测。用户指定范围或明确确认共用后才跨口共用。命令回显只作提示。
- GENERIC 依据分层组号、文字与图标核对 B/U，不猜上下行。坏事件按 C → EV → owner 及 host 字段定位，不能按坐标猜测。
- RRU 无记录或波长为空时仍核对已知端口、BBP 波长与链路，跳过 RRU 波长数值比对。若 U-03 适用且已确认绘图字段为空，还需核对可见的 `NULL`。两端波长都有时分别核对。只验选定的图，共用一份探测结果，预期链路只推导一次。依据可用波长和已审核规则分别核对连接器名称。

单独提供 DSP OPTPATHQUALITYDET 时，把文件路径直接交给脚本。本次探测事实只取解析 JSON 的 retCode、downlinkNodes、uplinkNodes、downlinkDiagnosis 和 uplinkDiagnosis，禁止从实图补预期。先按规则推导链路，再用 verify_svg.py 的摘要核对。仅在有差异或规则缺证据时合并编号，使用同一快照补查。验收默认不查 Java，只有复杂坐标且已获许可时可以查看对应计算方法。

补查用 `--details TOKEN` 接验图结果编号，再接图内编号。指定 `--only`、`--fields` 和 `--max-bytes 3800`。路径不明用 `--paths` 替代 `--fields`，见[字段表](skills/topology-verify/references/svg-tool.md)。查组内文字用 `G010 --only texts`，不追加全图分类。只查需要核对的具体字段，禁止拉整条事件的 data 或整个弹窗。例子中只核对诊断表的位置和状态。

```bash
python -B skills/topology-verify/scripts/verify_svg.py --details TOKEN D01 D02 --only diagnostics --fields "direction,rows[].position,rows[].status" --max-bytes 3800
python -B skills/topology-verify/scripts/verify_svg.py --next CURSOR
```

小结果直接核对。大结果先核对本页 items，再用本页 next 字符串替换 CURSOR 自动继续。若 next 为数字，在原查询追加或替换 `--page N`。按 path 合并字段，按 start 还原数组或文本。核对页码连续，读到 complete 为 true 且 next 为空。超限不能成为跳过验证、判定待确认或要求用户翻页的理由。

## 手动排查

以下为手动查询和差异排查用法。在 svg_tool.py 所在目录执行。路径用引号。不需要读取整张 SVG 或完整导出 JSON。

1. 分别运行 `python svg_tool.py summary A.svg` 和 `python svg_tool.py summary B.svg`。核对画布、状态、缺标数、事件和告警。若只有一张图，跳过比较。
2. 先读问题单与已确认知识库，写出一个可证伪的预期。举例，器件的提示应展示输入数据中已确认的合并损耗。禁止根据实际代码反推预期后直接判通过。
3. 按问题选择查询。器件定位使用 `find A.svg --icon <模板名>`，提示使用 `events A.svg --type messageTip`，再按编号 `detail A.svg --id EV004`。表格使用 `tables A.svg --id EV001 --full --limit 1`，从绑定组向上找范围时用 `tree A.svg --id G011`。各命令前加 `python svg_tool.py`。只在需要检查协议编码时用 --raw。
4. 先运行 `python svg_tool.py diff A.svg B.svg --limit 3` 查看数量及影响范围。再用 --section、--kind、--keyword 过滤，--full 查看字段。more 为 true 时继续翻页。通过前后文件的 UID 与 path 分别核对，不能用同一 UID 跨文件定位。
5. 主动排查目标外变化。区分配置变化、图元位置变化和业务错误，区分模板数量与实际设备数量。属于不同原始数据的样例不得判定为回归。无唯一标识或有效证据时标为待确认。
6. 输出结论、来源文件、业务对象、定位路径、预期与实际、其他影响、未验证项。静态事件配置正常不能证明点击有效。需留档时运行 `python svg_tool.py diff A.svg B.svg -o diff.json --html diff.html`，不要把全量报告塞入上下文。

## 遇到多层叠图时

先列组，再读取目标子树。不要假定存在固定的状态名。以下命令可以直接对工程里的合成示例运行。

```bash
python svg_tool.py layers examples/layers.svg --fields uid,label,stats
python svg_tool.py groups examples/layers.svg --group DETECTING --depth 1 --fields uid,label,children,stats
python svg_tool.py events examples/layers.svg --group DETECTING --fields uid,owner,group_uid,type,key,label
python svg_tool.py detail examples/layers.svg --group G009 --id EV002
python svg_tool.py extract examples/layers.svg --group G009 --raw
```

- 从 layers 的顶层容器出发。如果只有一层，继续用 groups 查看它的子组。仅在定位到目标组后使用 --raw，避免一次读取整张图。
- 同一 ID 可能出现在多个组里。通过原始 class、原始 ID 和 XML 路径区分同名分组。用 group_uid 找到最近的 g，用 owner 核对事件绑定节点。统计时区分 direct 和包含后代的 stats，避免父子组重复计数。
- 对比整图时关注 layer_label。针对单个组的局部对比，分别用 extract 生成两个独立 SVG 后执行 diff。不同文件中的编号可能变化，分别确认目标。交互若依赖祖先事件或兄弟组，必须回到完整模板验证。
