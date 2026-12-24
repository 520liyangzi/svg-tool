# SVG 拓扑图工作台

本地预览 SVG 原图和可点击的 HTML 模板，按需查询图元、坐标、文本和事件，对比两次绘图结果。仅需 Python 3.9 或更高版本及现代浏览器，运行时无需安装第三方包。工具包含合成样例，不含生产数据或业务组件。

## 双击启动

1. 下载并完整解压工程，双击 Windows 下的 `Start.cmd`。其他系统可执行 `python3 desktop.py`。
2. 会自动打开 `http://127.0.0.1:随机端口/`。保留终端窗口，按 Ctrl+C 停止服务。若浏览器未启动，请复制终端显示的完整地址。也可以执行 `python desktop.py --port 8765 --no-open`。
3. 第一次可点右上角 **加载示例**，点击右侧 P1 查看损耗，换到图 B 观察文案变化。再点 **对比 A / B**，差异明细中应只有一条事件字段变化。

## 历史记录与恢复

- 首次点击 **手动输入 JSON**，即可在编辑器中输入或粘贴数组。已有图时点 **输入 / 编辑 JSON**，可直接改当前内容或点 **新建空白**。记录名可选，点 **保存并预览** 或按 Ctrl+Enter 后保存。未提交的输入框草稿不会保存。
- 每次导入文件、保存手动输入的 JSON 或应用选填字段，都会新增一条记录。即使文件同名也会保留旧版本。一次导入多张图会作为一条记录保存，ZIP 保存解压后的 SVG 内容。
- 点 **历史记录** 可按名称搜索、下载数据 JSON，或将任意两次记录分别打开到图 A 和图 B 进行对比。时间使用当前电脑的本地时间，精确到秒。打开旧记录、切换分组或对比不会新增记录。
- **清空当前图** 只清空当前工作区。要从本机移除记录，可在历史列表里逐条删除，正在显示该记录的 A、B 也会同时清空。记录不会自动过期。
- 等待“已保存到本机”后刷新页面或重启服务，会恢复 A、B 数据、当前工作区、多图选择、最新上传的 HTML 及替换方式。预览从整图重新开始，模板脚本的点击状态不会保留。内置示例仅供临时预览。
- Windows 默认目录为 `%USERPROFILE%\.svg-tool`，其他系统通常为 `~/.svg-tool`。数据库文件为 `history.sqlite3`。服务随机端口变化、移动或更新项目文件夹都不会影响该目录。可用 `python desktop.py --data-dir "D:\svg-records"` 指定独立目录，启动窗口会打印实际路径。
- 数据与模板以明文保存在本机。请妥善保护数据库和导出文件，避免在共用账号下存放敏感数据。请勿把数据目录提交到代码仓库。出现本机存储异常时，请先手动下载要保留的数据，再检查磁盘空间和目录权限。
- 本版开始记录。旧版已因刷新丢失的内容无法找回，原始 SVG、JSON 与 HTML 需要重新导入一次。

## 双预览与数据录入

| 操作 | 工具行为 |
|---|---|
| 导入 SVG、拖入文件或上传单图 ZIP | 原始 SVG 文本直接填入 `data[0].image`。其余字段用空字符串或空数组。 |
| 一次选择多张 SVG | 所有图片放入同一组的 data 列表。左侧可选择图片，右侧由模板控制切换。 |
| 填写字段 | 设置分组名称 tag、图例 legend、图片名称 subTag 及 additionalInfo，可添加多条或全部留空。 |
| 手动输入、粘贴或上传 JSON 文件 | 读取完整的 List&lt;TopoData&gt;，支持多组多图。保留用户传入的可选和扩展字段。 |
| 输入 / 编辑 JSON | 查看或修改完整请求体，可以新建空白内容、填入示例、格式化、命名和下载。 |
| 上传模板 | 保存在本机，A 和 B 共用，刷新和重新启动后自动恢复。放大右侧区域可交互操作，可下载已填充数据的 HTML。 |
| 兼容 data-info | 默认关闭。勾选后仅在交互预览及下载的 HTML 中使用兼容副本，原始 SVG、JSON、历史记录不变。可取消勾选对照原图。 |
| 对比 A / B | 切换到图 B 导入第二份数据。各组选定一张 SVG 后点击对比，下载 HTML 报告或差异 JSON。 |

结构解析、对比和静态验收会自动兼容环境导出的事件。工具优先读取标准 JSON，失败后只尝试修正内嵌 SVG 或 HTML 标签中的多余转义引号，保留普通文本和路径中的反斜杠。只有重新解析得到事件对象或非空对象数组才采用恢复结果。检查项 `recovered_data_info` 按原始属性计数，同一属性内的多条事件只计一次。未能解析的属性仍标记 `bad_data_info`。对比只按恢复后的语义计算事件差异，原始格式问题可在检查项中查看。

要定位转义发生在哪一步，请比较接口 JSON 正常解码一次后的 `image`、保存的 SVG 和组件实际读取的 `data-info`。兼容预览只能证明副本在所用模板中的表现。

输入 JSON 示例，image 字段填写 SVG XML 字符串。

```json
[
  {
    "tag": "链路 1",
    "legend": [{"icon": "", "text": "端口"}],
    "data": [{
      "image": "<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 80 80'><circle cx='40' cy='40' r='28' fill='teal'/></svg>",
      "subTag": "端口 1",
      "additionalInfo": [{"text": "测试数据"}]
    }]
  }
]
```

## 分层查看一张 SVG

点右上角 **分层示例** 可加载 [layers.svg](examples/layers.svg)。两层复用了相同的位置、器件名和提示 ID。全图绘制时，后画的蓝色层覆盖绿色层。点击 **otdr-detect NORMAL**、**otdr-detect DETECTING** 可单独查看两种画面。勾选 **HTML 只看本组**，点击右侧合分波器，两个提示分别显示“链路正常”和“正在检测，请稍候”。

1. **分组树** 按绘图区域的 `<g>` 实际嵌套建立，无需添加状态名或额外属性。最外层的每个 `g` 都是一个顶层分组。共同外壳下的状态组可在树里逐级展开。定义区内的组不计入，组外的绘图内容在全图中保留。
2. 可以按 class、ID、编号、路径检索。选择任意组，左侧预览、分类列表和导出范围一起切换。点击路径里的上一级返回父组，点 **全图** 恢复。展开事件、图元或文本记录后，也可以跳转到所属分组。
3. **查看 g 源码** 可复制单个 XML 片段。**下载本组 SVG** 会保留原画布、父级变换、样式、共享定义和组内事件，不裁切画布，不带祖先上的 data-info。文件会重新序列化，可能保留脚本等主动内容，请仅打开可信文件。**本组 JSON** 可交给 AI 阅读。**下载本组报告** 生成可离线打开的静态报告，报告内继续切换分组只会改变统计和列表。
4. **显示隐藏组** 临时去掉选中组和上层的隐藏属性或内联样式，保留子组自己的隐藏设置。XML 片段、JSON 的 hidden 字段、原始下载和原始 TopoData 不变。外部样式表、脚本切换和 Canvas 逻辑以实际模板为准。
5. 默认 HTML 收到完整数组。勾选 **HTML 只看本组** 后，右侧预览和交互 HTML 下载只传当前 TopoData 和当前图片，保留 tag、legend、subTag、additionalInfo 等字段，image 替换为独立分组 SVG。依赖父组事件、兄弟组或跨图切换时，请回到全图验证。

### 按组查询和导出

```bash
python svg_tool.py layers examples/layers.svg --fields uid,label,stats
python svg_tool.py groups examples/layers.svg --group DETECTING --depth 1
python svg_tool.py events examples/layers.svg --group "otdr-detect DETECTING"
python svg_tool.py icons examples/layers.svg --group G007
python svg_tool.py extract examples/layers.svg --group DETECTING -o detecting.svg
python svg_tool.py extract examples/layers.svg --group G009 --raw -o mux.xml
python svg_tool.py export examples/layers.svg --group G009 -o mux.json --html mux.html
```

- `--group` 支持本图的解析编号、XML 路径、`#id`、原始 ID、完整 class 或单个类名，区分大小写，类名按完整词匹配。多组重名时会列出候选编号供选择。示例里的 G007 和 G009 分别是检测层的 fiber 和 mux，换图后请重新查询。
- `groups --depth 1` 只列顶层，带 `--group` 时深度从选中组的 0 开始算。输出 depth 始终为原图层级。direct 是直接归属，stats 包含嵌套子组，groups 数量不含该组本身。图元按 data-icon 等规则计数，模板内部的装饰线条等不会重复统计。
- `group_tree` 记录分组层级，`groups` 保留原有容器记录。带 data-icon 的 g 同时是图元和分组，沿用 E 编号。事件按绑定节点计数，组外祖先绑定只保留相关引用编号。子树导出的 UID、XML 路径、父组编号沿用整图坐标，summary 中的文件名、字节数、画布仍指向原文件。
- `extract` 仅创建新的 SVG 或 XML 文件，不覆盖已有文件。需要显示隐藏组时，在独立 SVG 导出或 `export --html` 时加 `--reveal`。
- **对比 A / B** 使用两张完整 SVG。按顶层分组隔离配对，HTML 差异报告可筛选图层。分组标识由自身的业务 ID、原始 ID、类名集合、分组名称及相同标识的出现顺序组成。匿名或完全同名的组调序后无法保证一一对应。若只对比某个子组，可先分别提取再执行 diff。

## 接入自己的 HTML

通过右侧的“上传模板”选择文件。本机只保存最近一次有效上传的模板。回看所有记录时都使用当前模板，上传模板优先于目录模板。点“移除”并确认后会删除上传的模板，有目录模板时自动回退。也可以将常用模板放到 [templates](templates/README.md) 目录，命名为 `topology.html`，刷新页面自动加载。该本地文件已加入 .gitignore。

```html
<script>
  const topoData = ${topoData};
  // 在这里把 topoData 传给已有渲染组件。
</script>
```

- **自动转义** 支持上述写法及 `JSON.parse('${topoData}')`。工具会对脚本中的尖括号、引号和换行做必要转义，运行时仍是原始字符串。
- **原样替换** 对所有占位符插入序列化后的数组，不处理外围引号。模板已自行处理转义时适用。
- 左侧使用白名单静态预览。右侧默认使用原始 SVG 及完整数组，实际点击、按钮、切图和弹窗由上传的 HTML 实现。[示例模板](examples/interactive.html) 只演示提示和静态/激活状态切换。
- 模板请使用可信的 UTF-8 单文件，内嵌 CSS、JS、字体和图片。预览采用带 sandbox 的 iframe，允许脚本，限制外部请求、同源存储和访问父页面。依赖外部基础设施的模板可能无法直接运行。下载的交互 HTML 保留模板代码，单独打开时不带工作台提供的隔离。
- 页面只在本地处理数据。历史记录和下载结果包含实际业务数据，请自行保管。分享或提交工程前请检查模板、数据和导出的报告。
- ZIP 上限 34 MiB，单张 SVG 及模板上限 32 MiB。使用单文件 JSON 导入时上限 64 MiB。单次记录写入请求约 128 MiB，批量导入大图时可拆成多次。

## 规划图

[亿图图示源文件](docs/拓扑图自动化验证规划.eddx) 包含三页。除当前工具外，还展现后续 AI 走单与自动化验收计划。

| 规划内容 | 可在线查看的 SVG |
|---|---|
| 五阶段建设路线及验收依据 | [01 建设路线](docs/page1.svg) |
| 从问题单到双预览的目标架构 | [02 目标架构](docs/page2.svg) |
| 自动复现、修复、验证及人工分支 | [03 问题单处理](docs/page3.svg) |

## 用 topology-verify 验图

给 CodeAgent 三份材料即可。原始数据支持 MML 回显、JSON、日志及表格。另附已审核的绘图规则、实际 SVG 或单图 ZIP。DSP OPTPATHQUALITYDET 回显由本地 Python 解析，其他输入按内容识别。AI 根据原始事实和规则推导预期，再与 svg-tool 拆解出的图形证据核对。输入可留在内网。

**直接使用**　让本机 CodeAgent 读取 [SKILL.md](skills/topology-verify/SKILL.md) 并按指令执行。以下是一条可直接试用的请求。

```text
请按 skills/topology-verify/SKILL.md 执行静态验收。
原始数据用 examples/verify/result.mml.txt，已审规则用 examples/verify/rules.md，
实际图用 examples/after.svg。只给出结论、覆盖数量、异常证据和待确认项。
```

**自动安装或更新**　在本地 `svg-tool` 工程根目录运行一条命令。以后拿到新版工程，重复执行同一条命令即可。

```bash
python install_skill.py
```

Windows 默认安装到 `%USERPROFILE%\.agents\skills\topology-verify`，其他系统使用 `~/.agents/skills/topology-verify`。脚本只使用本地工程文件，无需联网，不会自动拉取 GitHub。需要 Python 3.9+，无需额外的 Python 包。

- 首次运行会创建目录并安装完整的解析工具。已有版本与本地工程一致时直接跳过。
- 有变化时会先完整备份旧目录，打印备份位置，再更新自带的脚本和说明。单独添加的知识库文件会保留。直接修改过的自带文件可从备份找回。
- 手动复制过工程里的 `skills/topology-verify` 时，脚本会补齐缺失的工具。遇到无法识别的同名目录会停止，避免误覆盖。

如需改用其他技能父目录，可运行 `python install_skill.py "D:\CodeAgent\skills"`。原有的 `--update` 参数仍可用，表示仅升级已有安装。

**核对演示**　[MML 回显](examples/verify/result.mml.txt) 和 [JSON](examples/verify/input.json) 是等价的合成输入，任选其一。[演示规则](examples/verify/rules.md) 仅用于这组样本。对 [before.svg](examples/before.svg) 应有 7 条规则通过。对 [after.svg](examples/after.svg) 应定位到 R07，P1 提示使用了合并损耗 2.36 dB，而规则要求单点损耗 1.12 dB。

### OTDR 批量盲测和断点续跑

本地已有上百条用例时，请直接使用 [AI 批量提示词](AI_USAGE.md)。默认只测数据组装，跳过重新选口和原始 MML 解析。

| 文件 | 内容 |
| --- | --- |
| `cases.json` | 之前的 cases 数组格式。每例 name 唯一，端口和探测时间可相同 |
| `responses.json` | 以 name 为键，值为该例完整的实际响应数组。也可按 `<name>/response.json` 分别放置，每例二选一 |
| `<name>/actual.svg` | 仅同时验图时使用 |
| `expectations.json` | 可选，单独保存自检答案，如 `{"A":[],"B":["D-02"],"C":["D-04","N-01"]}` |

编号示例中 A 预期通过，B 应发现 D-02，C 应发现两个问题。未标注的案例仍验收，不参与命中率统计。不要把自检结论写进业务字段。判断的是程序是否正确处理了输入，出现光纤故障等业务数据本身不算验收失败。

工具自动按案例数和数据量切批，默认每批最多 10 例或 64 KiB，单个超大案例保持完整。每个工作者连续核对多批，复用知识库。报告包含案例索引、原始证据链接、组装与绘图的判定和错误定位。AI 给出业务判定，脚本负责分批、覆盖检查与汇总。仅执行 prepare 不会调用模型。

需要手动跟踪进度时可用以下命令。运行前准备新的输出路径。`rules.json` 是由 AI 从已审规则提取的编号清单，如 `{"assembly":["D-01","D-02"]}`。省略 --rules 时不检查漏掉的规则编号。

```bash
python -B skills/topology-verify/scripts/verify_batch.py prepare "D:\OTDR\cases" --out "D:\OTDR\run01" --kb "D:\OTDR\assembly.md" --rules "D:\OTDR\rules.json"
python -B skills/topology-verify/scripts/verify_batch.py status "D:\OTDR\run01"
python -B skills/topology-verify/scripts/verify_batch.py finish "D:\OTDR\run01" --expectations "D:\OTDR\cases\expectations.json"
```

准备后由 CodeAgent 根据 [分批作答约定](skills/topology-verify/references/batch-review.md)核对 todo 并写入 answers。中断时先运行 status，仅补待办。判定完成后才运行 finish 核对答案，不能把预期失败命中当成业务通过。没有预期答案时省略 --expectations。原始输入、知识库或编号清单变化时使用新输出目录。

### OTDR 多项规则并行验收

用支持 SubAgent 的 CodeAgent 验图时，主任务在一份结果快照上并行分配以下四组。单图和多图使用同样的分工，避免每张图都重复加载知识库。只查一类规则时直接执行。

| 执行方 | 规则 | 负责内容 |
|---|---|---|
| 主任务先推导一次 | D（30 条） | 转换、链路组装、诊断建议及双向下标映射 |
| layout | P / C / L（35 条） | 画布、双排布局和坐标 |
| elements | F / N / M（24 条） | 光纤、连接器双态及合并编号 |
| devices | B / U / T（21 条） | BBP、RRU 和探测状态提示 |
| events | E（19 条） | 事件顺序、联动键、按钮和建议卡片 |

编号范围用于分工，判定依据来自用户审核的知识库。无需把大文件手工拆成四份。支持 `## 1. 公共绘图规则`、`## 第 2 章 数据规则` 等 Markdown 标题。以下命令可预览 3 个可用子代理时的分配和各章行号，无法可靠定位的章节返回 null，按实际标题或编号定位。

```bash
python -B skills/topology-verify/scripts/review_plan.py --kb "D:\OTDR\rules.md" --slots 3
```

子代理由宿主调度，脚本仅生成分工和行号索引。三个名额时由主任务同时核对 E 类。无子代理可用时按同一规则分组串行核对。完整示例 EX、待确认项 Q 及未定义的基线和告警章节不计为已验证规则。汇总时按图号、图层、规则和业务对象去重，检查遗漏与矛盾。详见[并行分工](skills/topology-verify/references/parallel-review.md)。

### OTDR 多端口目录验收

可以直接使用[验收提示词](AI_USAGE.md)。已有测试输入时，把 `cases.json` 与每个案例的真实响应数组交给 CodeAgent 即可校验组装。单个 case 的 DOWN 和 UP 都在同一数组中，按 probeType 定位方向。多个 case 共用相同端口和探测时间时，提供 case 名和响应文件的对应关系。例如 `A/response.json`、`A/actual.svg` 对应 name 为 A 的案例。只测组装可省略 SVG。

原始回显模式先列清单。选好后导出这一轮的数据组装输入，使用新的本地报告目录。例如下面两条命令（替换 TOKEN、探测时间和文件路径）。

```bash
python -B skills/topology-verify/scripts/verify_case.py "D:\OTDR\case01" --sfp a.txt --optpath b.txt --inventory
python -B skills/topology-verify/scripts/verify_case.py --resume TOKEN --pair P1 0-180-0-0 F1 --detect-time "2026-03-21 19:36:43" --case-name A --export-cases "D:\OTDR\report01\cases.json"
```

- 选口前后都可以传入本次时间，未提供时导出 null。链路类型默认为 CHAIN，可通过 `--chain-type` 指定。已有导出文件不会被覆盖。
- 只提供下行时不补上行。明确没有探测回显时，首次命令用 `--no-optpath` 替换 `--optpath b.txt`，保留 SFP 和基线。查询失败不等于本次无探测。
- 命令行负责解析和导出输入。CodeAgent 按[分阶段检查和报告要求](skills/topology-verify/references/case-review.md)对照组装知识库与绘图知识库，输出按案例分类的报告，附本地原始回显、两层 JSON、SVG、正确项和错误项。只有实图与响应时可单独验图。没有实际响应时不能判定组装通过。

给 CodeAgent 一个目录，放一份 DSP SFP、一份 DSP OPTPATHQUALITYDET 和本次要验的 SVG。有基线时再放一份基线 JSON。指定端口后可直接验图。只给文件时，AI 先展示 DSP SFP 的端口、波长和图号，再请你选择要验证的 BBP 和 RRU。可只选 BBP，也可一次给多组配对。

> 请验证 D:\OTDR\case01。a.txt 是 DSP SFP，b.txt 是 DSP OPTPATHQUALITYDET。line.json 是基线。只验 BBP 0-0-4-0 对应 RRU 0-200-0-0 的这张图，按知识库核对。

**DSP SFP 解析器已内置**　运行 `python install_skill.py` 即可安装或更新。目录验图自动调用 [parse_sfp_mml.py](skills/topology-verify/scripts/parse_sfp_mml.py)，无需先导出 JSON。单独解析可在工程根目录运行以下任一命令。

```bash
python skills/topology-verify/scripts/parse_sfp_mml.py a.txt
python skills/topology-verify/scripts/parse_sfp_mml.py a.txt --compact -o sfp.json
```

中英文动态信息表支持 UTF-8 和 GBK，可从文件或标准输入读取。跳过不在位端口，保留在位但不支持 OTDR 的端口。端口号按柜、框、槽、端口顺序组合。原始波长单位为 0.01 nm，`129100` 换算为 `1291` nm，`NULL` 保留为 `null`。

```json
[
  {"cn-sn-rn-port":"0-0-4-0","supportOtdr":true,"waveLength":1291}
]
```

可以用脚本输出的数组替代原始 SFP 回显。兼容原有 `ports` 列表、`port` / `wavelength` 字段及明确标有端口、波长和 OTDR 能力的简表。这些输入中的波长已经是 nm，直接使用。光路探测回显及 JSON 文件使用 UTF-8。

**直接验图**　用户指定的文件会直接使用，目录可以留有其他日志和 JSON。相对路径以验图目录为准，也支持绝对路径。只对未指定的输入自动识别。

```bash
python -B skills/topology-verify/scripts/verify_case.py "D:\OTDR\case01" --sfp a.txt --optpath b.txt --baseline line.json --pair 0-0-4-0 0-200-0-0
```

**基线可选。** 基线文件为 UTF-8 JSON 对象，根字段 `LineInfo` 是线缆数组。把文件命名为 `baseline.json`、`基线.json` 或 `otdr_baseline.json` 可省略 `--baseline`。使用其他名称或有多个候选时，首次执行目录命令（包括 `--inventory`）用 `--baseline` 指定文件。用 `--no-baseline` 可忽略已有基线。选口后按清单快照继续，自动调用 [otdr_baseline_chain.py](skills/topology-verify/scripts/otdr_baseline_chain.py)。多张图共用这一份基线，不同基线分批验。

| 输入 | `BASELINE.hasBaseline` | 核对方式 |
| --- | --- | --- |
| 能拼出 BBP 到 RRU 的链路 | `true` | 按有基线规则使用 `chain` 的节点、光纤长度和顺序 |
| 未提供、明确忽略或 `LineInfo=[]` | `false` | 按无基线规则核对 |
| 指定文件缺失、JSON 损坏、缺少首段、断链等 | `null` | 显示原因，仅将依赖基线的规则列待确认 |

基线链路不覆盖本次探测结果。基线里的 MUX 节点和各图按波长选出的合分波器组分别核对。脚本按 MUX ID 串联最多三段，未按 Java 的 BBP 和 RRU 板位条件筛选。存在多个候选时按原顺序取第一条并提示。缺失长度默认填 0，第三段按原逻辑落到 RRU。遇到长度缺失或第三段终止值异常时，提示相应判断待确认。长链按从 0 开始的 `start` 顺序合并，合计应等于 `total`。

如需单查基线，默认输出交错链路数组，`--report` 输出含状态和提示的 JSON。省略文件时可从标准输入读取。

```bash
python -B skills/topology-verify/scripts/otdr_baseline_chain.py "D:\OTDR\case01\line.json" --pretty
python -B skills/topology-verify/scripts/otdr_baseline_chain.py "D:\OTDR\case01\line.json" --report
```

**RRU 波长可选。** 上例即使 SFP 只列出 BBP，仍会核对图中两个端口、BBP 的 1291 nm 和上下行链路。RRU 不在清单或波长为 null 时，跳过数值比对。若已确认绘图字段为空且 U-03 适用，仍需核对可见的 `"NULL"`。仅凭 SFP 缺少对端记录不能推定该字段为空。两端波长均已知时分别比对。连接器名称按可用波长和审核过的绘图规则判断，命中彩光命名规则时应完整显示“合分波器或连接器”。

**合分波器选组**　选口后自动调用 [determine_mux.py](skills/topology-verify/scripts/determine_mux.py)。每个目标在验图摘要里有一行 `MUX`，包括图号、两端地址、SFP 波长、`hasMux`、型号和该型号支持的三对波长。多图即使共用一份探测数据，也按所选端口分别判断。AI 按每张图的结果和审核规则核对图元、位置、名称及事件。

| BBP / nm | RRU / nm | 选组结果 | 依据 |
|---|---|---|---|
| 1271 | 1291 | TYPE_ONE | 双端命中 1271-1291，支持反向 |
| 1291 | 缺失 | TYPE_THREE | 按映射表补 1351，仅用于选组 |
| 1471 | 缺失 | TYPE_TWO | 按映射表优先补 1491 |
| 1271 | 1311 | 无 MUX | 双端已知，未命中，不再补值 |

`source=pair` 使用双端实测值，`source=WAVE_LENGTH_MAP` 按配置顺序取首个包含 BBP 波长的配对。`matchRruNm` 是选组时使用的对端值。缺失时原始 `rruNm` 仍为 null，不能用于推断 RRU 端口或替代 U-03 的文字判断。没有匹配组时 `hasMux=false`。BBP 缺波长、波长冲突或不符合整数 nm 要求时 `hasMux=null`，按 reason 标注依赖项待确认。

以下命令只用于单独核查选组。默认输出波长组，带 `--json` 输出匹配依据。

```bash
python -B skills/topology-verify/scripts/determine_mux.py 1271 1291
python -B skills/topology-verify/scripts/determine_mux.py 1291 --json
```

**命令行自动选择**　直接运行目录命令且没有指定选口或 `--inventory` 时，单图、单份光路输入、SFP 去重后只有一个明确支持 OTDR 的端口，且该端口无冲突、其他端口均明确不支持时，直接验图。报告标明唯一候选，不推断 RRU。多图、多候选或能力不明时仅列清单。

**端口来源**　OPTPATH 的端口表、JSON 顶层 bbpInfo 和命令回显单独标示，MML 附行号。命令回显只作参考。自动选择时若表格或 JSON 与候选口不一致，仍检查端口和 SVG，暂不绑定探测结果。已指定目标时按约定共用一份光路探测。若确认唯一候选也能跨口使用本次探测，在原目录命令加 `--shared`，差异仍保留。

**先列清单再选图**　用 `--inventory` 显式只列清单。P1、P2 表示端口，F1、F2 表示图。随后用首行的快照编号替换 TOKEN，按需选择下面一种继续方式。

```bash
python -B skills/topology-verify/scripts/verify_case.py "D:\OTDR\case01" --sfp a.txt --optpath b.txt --inventory
python -B skills/topology-verify/scripts/verify_case.py --resume TOKEN --pair P1 0-200-0-0 F1
python -B skills/topology-verify/scripts/verify_case.py --resume TOKEN --port P1 F1
python -B skills/topology-verify/scripts/verify_case.py --resume TOKEN --pair P1 P4 F1 --pair P2 P5 F2
```

- `--pair` 依次指定 BBP、RRU 和可选图号。只提供 BBP 时用 `--port`，可以附图号。指定图号后只解析目标图。未指定时单图直接核对，多图按所选 BBP 唯一匹配。其他支持 OTDR 的端口不计缺图。
- 选中的图共用一份探测结果，预期链路只推导一次。命令头不会限制范围，旧版 `--shared` 参数不会自动选中全部端口。每张图独立核对其端口和波长。
- 清单与验图结果使用不同快照，保留 30 分钟，不保存原始回显。用清单编号继续不会重新解析 SFP。每页最多 3800 字节，清单 INVENTORY 与结果 RESULT 都会给出 NEXT，单独用 `verify_case.py --page TOKEN 2` 翻页，不加 `--resume`。补查 `verify_svg.py --details` 时使用**验图结果**编号。禁止缓存时加 `--no-cache`，后续需重新传入目录和范围。

- GENERIC 模式按根图层列出重复端点的组号、文字编号、可见状态与值。NORMAL 和 DETECTING 中重复的同一端点只计一次。层间冲突、同层多设备分别提示。此证据可用于核对 BBP 和 RRU，不能证明上下行方向。

**可选的自定义解析器**　若工程下已有 `local/parse_sfp_mml.py`，安装时会单独复制为 `scripts/parse_sfp_mml_local.py` 并优先使用。旧版本安装的私有脚本也会保留。要恢复内置版，移走工程和安装目录中的这两个自定义文件即可。自定义脚本接收回显绝对路径，60 秒内将 UTF-8 JSON 写入标准输出，日志写到标准错误。工具不执行验图目录里的脚本。

### 单独验证 OTDR 光路

直接把本次 DSP OPTPATHQUALITYDET 的 UTF-8 原文件（例如 `mml.txt`）、已审规则和 SVG 或单图 ZIP 作为附件交给 CodeAgent。也可以提供它能访问的路径，文件名和目录不限。推荐给原文件，避免聊天框改变表格空白。下面的指令可直接使用。

> 请用 topology-verify 验证附件。用 mml.txt 原文件路径执行解析脚本，按 rules.md 推导预期，与 actual.svg 摘要核对。只报告异常及待确认项。

若已有自己脚本生成的 JSON，可以直接拿它替代 `mml.txt`，不要同时给两份输入。要让模型只接触筛选后的结果，可在本机先运行下面第一条命令，再单独交付标准输出。已粘贴到会话的原文无法撤回。

```bash
python -B skills/topology-verify/scripts/parse_opt_path_mml.py examples/verify/otdr/input.mml.txt --verify --check
python -B skills/topology-verify/scripts/verify_svg.py examples/verify/otdr/actual.svg
```

1. 探测结果只使用本次五字段 JSON。普通模式和 `--verify` 仅排版不同。`--check` 将缺失的节点表或解析失败原因单独写到标准错误。六列之间支持连续空白和制表符，空格被压缩时只兼容能明确拆成六列的中文行。保留节点原序和损耗、反射率的字符串精度。`retCode=0` 只说明命令成功。
   - 上下行节点表各自校验。结果个数匹配明细行数或不同 `nodeNumber` 的个数即可。例如 12 行含 9 个不同编号，声明 12 或 9 均保留全部 12 行。两者都不匹配时该表返回 `null`。
   - 诊断段按建议条数精确校验。字段归属由段标题决定，正文提及另一方向不能单独证明错位。缺段、缺计数或计数不符返回 `null`，明确 0 条返回 `[]`。
2. 结合[示例规则](examples/verify/otdr/rules.md)推导预期。验证器只提取实际图的结构和事件，分排和共用图线均按 BBP 到 RRU 展示。弹窗中的测量位置沿发端累计，不能反推预期。图元缺标时，仅在本次输入里存在唯一匹配的已标模板时显示推定名称。多个图层不强行拼接。布局不支持时复用同一份解析结果，输出通用批量表。
3. 首轮输出最多 3800 个 UTF-8 字节，多张图合计。默认包含关键事件开关，`S` 表示 defaultShow，`A` 表示 defaultActive，`1/0` 表示布尔 true/false，`?` 表示缺失或非布尔。示例中 3 个节点的 6 个开关可直接核完。出现 `PARTIAL` 代表有内容未展示，仅当规则仍缺证据时用验图结果首行 SNAPSHOT 后的编号替换 TOKEN，合并需要的编号，只取需要验证的字段。不要让模型打开持久化的完整输出。

```bash
python -B skills/topology-verify/scripts/verify_svg.py --details TOKEN N01 N03 N05 --only events --fields owner,data.messageTipDesc.defaultShow,data.toggleDesc.defaultActive --max-bytes 3800
```

[合成样例](examples/verify/otdr/actual.svg)故意将下行 BBP 的 defaultShow 和上行 RRU 的 defaultActive 设为 true，对应规则 4 的两处违规。使用 `--fields` 时，缺失字段省略，显式 null 或 false 原样保留。也可用 `--only icons,texts` 核对图标和文字。多图同时传入时，用 `F1:N02 F2:N05` 区分编号。人工排查时给首轮命令加 `--full` 可查看长摘要。

### 大事件和弹窗按字段分批补查

先写 `--details TOKEN`，再列图内编号。`--only` 限定分类，`--fields` 限定字段。路径未知时换成 `--paths` 只取字段名。按钮的 `disable` 简写会返回实际存在的 `data.buttonDesc.disable` 或 `data.buttonDesc.buttonDesc.disable`。更多路径见[补查字段表](skills/topology-verify/references/svg-tool.md)。弹窗优先查摘要中的 D 编号，`rows[].status` 只读每行的状态，`rows.0.status` 只查第一行。遇到 `bad_data_info` 按告警中的 EV 反查 host 的宿主、祖先和子树标识，身份不明时保留未知。只查组内文字用 `G010 --only texts`，`G010 texts` 会追加全图文字。下面为独立示例，请按实际摘要替换编号。

```bash
python -B skills/topology-verify/scripts/verify_svg.py --details TOKEN EV003 EV005 --only events --paths --max-bytes 3800
python -B skills/topology-verify/scripts/verify_svg.py --details TOKEN EV003 --only events --fields owner,data.buttonDesc.action.type,disable --max-bytes 3800
python -B skills/topology-verify/scripts/verify_svg.py --details TOKEN EV005 --only events --fields owner,host.semantic,host.source,host.ancestor,host.layer --max-bytes 3800
python -B skills/topology-verify/scripts/verify_svg.py --details TOKEN G010 --only texts --fields text,hidden,layer --max-bytes 3800
python -B skills/topology-verify/scripts/verify_svg.py --details TOKEN D01 D02 --only diagnostics --fields "direction,rows[].position,rows[].status" --max-bytes 3800
```

`--max-bytes 3800` 限制每一批的 UTF-8 字节数，包含末尾换行。小结果保持原有 JSON 格式。大结果会直接返回第一批明细，CodeAgent 自动续查至末页，无需人工拆分编号、翻页或重跑整图。手动排查时使用返回的 next 字符串替换 CURSOR。

```bash
python -B skills/topology-verify/scripts/verify_svg.py --next CURSOR
```

- 每批 items 给出 path 和 value。同路径的对象按字段合并，数组和长文本按 start 从 0 开始的行下标或字符偏移还原。页码应连续，直到 `page=pages`、`complete=true`、`next=null`。缺少一页不能当作验证通过。
- 本地程序可加 `--all-pages`，一次调用按行读取全部 JSON 批次。上限按行计算，不限制整段输出。给 AI 时使用默认的按页续查，避免把所有明细一次性塞入会话。
- 系统临时目录只保存本轮快照及已选字段的分页。续页直接定位所需批次，沿用原快照的 30 分钟有效期，过期文件在创建新快照时清理。输入变化后旧游标失效。
- 禁止临时落盘时首轮加 `--no-cache`，需要明细时用 `--select N01,N03,N05`。无缓存或分页缓存不可写时 next 为数字，保留原查询，追加或替换 `--page N`。此模式会重新计算查询，可用 `--all-pages` 一次读完。

更多用法见[批量取证说明](skills/topology-verify/references/svg-tool.md)。旧的 `scan.py --batch` 和 `otdr_routes.py --format ai` 可独立使用。静态验收不执行 MML 或实际点击。

## 命令行与 AI 集成

在本工具目录内运行。路径带空格时请加双引号。Linux 可用 python3 替换 python。先试如下合成样例，预期只有一个事件提示文本字段变化。

```bash
python svg_tool.py summary examples/before.svg
python svg_tool.py events examples/before.svg --type messageTip
python svg_tool.py diff examples/before.svg examples/after.svg --pretty
```

### 解析原图和查细节

```bash
python svg_tool.py summary examples/before.svg --pretty
python svg_tool.py icons examples/before.svg --state static
python svg_tool.py find examples/before.svg --icon port
python svg_tool.py detail examples/before.svg --id E003
python svg_tool.py events examples/before.svg --id E001
python svg_tool.py events examples/before.svg --type messageTip
python svg_tool.py tables examples/before.svg --id EV001 --full
python svg_tool.py texts examples/before.svg --keyword "P1"
python svg_tool.py search examples/before.svg --keyword port_01
python svg_tool.py detail examples/before.svg --id EV001 --raw
python svg_tool.py tree examples/before.svg --id G002
python svg_tool.py links examples/before.svg
python svg_tool.py shapes examples/before.svg
python svg_tool.py check examples/before.svg --keyword missing_ref
python svg_tool.py export examples/before.svg -o B.json --html B.html
```

### 对比新旧 SVG

```bash
python svg_tool.py diff before.svg after.svg --section events --kind modified
python svg_tool.py diff before.svg after.svg --section icons --keyword port --full
python svg_tool.py diff before.svg after.svg -o diff.json --html diff.html
python svg_tool.py diff before.svg after.svg --fail-on-change
```

- 列表默认返回 20 行，超过后用 --offset 20 继续，--limit 0 取消条数限制。--full 返回每行的完整记录。--fields uid,icon,bbox,events 只选指定字段。--pretty 为 JSON 缩进。
- diff 的终端输出默认只展示每条前 5 个差异字段及短值。--section 可取 canvas、events、icons、texts、links、shapes、structure。--kind 可取 added、removed、modified。diff 的 --output 和 --html 总是保存全量对比，终端过滤条件不会限制这两个文件。export 保存所选范围的完整解析。
- 返回码 0 表示执行成功。--fail-on-change 在 diff 有差异时返回 1。--strict 在任何输入有告警或错误时返回 1。不可解析、参数错误和 I/O 失败返回 2。建议先用普通模式，重复 ID 等风险提示不一定影响实际显示。
- 解析输入上限为每张 32 MiB，最大深度 110，最多 18 万个节点。不接受 DTD、实体声明或加密 ZIP。指定的输出路径可覆盖已有报告，请使用新目录。报告可能包含业务文本，请按内网数据管理要求保管。

## 怎么读输出

| 对象 | 说明 |
|---|---|
| E001 | 一个图元实例。优先使用 data-icon，缺少时保留 (unmarked) 并告警。没有按文件名、坐标或尺寸猜测类型。 |
| G001 | SVG 根节点或分组。children 和 parent 用于追踪结构。 |
| EV001 | data-info 数组中的一项，owner 为绑定节点，index 从 0 开始。嵌入 JSON 的小 SVG 在 data 中保留标签与指纹，原内容见 detail --raw。 |
| T001 | 一个 text 节点，包含 tspan 文本和样式。anchor 是文字锚点。 |
| L001 | 线段、折线或开放描边路径候选。geometry_only 只有几何证据，explicit 表示给出 data-source 和 data-target。 |
| S001 | 模板外手绘图形，例如一个箭头。 |
| checks | 问题类型、级别和 XML 路径。重复 ID 按名称分组，完整记录中有全部位置。 |

文档内编号仅用于当前文件查询，两个 E003 不一定是同一业务对象。path 为忽略命名空间前缀、同类兄弟从 1 编号的节点路径。detail --raw 返回 XML 重新序列化的片段，不保证引号、空白和前缀与源字节一致。

- 普通小 SVG 作为一个模板实例。static 与 active 是同一交互可能使用的不同分支，均进入统计。hidden 只读内联样式和属性，不代表 Canvas 最终可见性。defs 等定义不当作展示实例，use 读取本地唯一引用的模板名及签名，不展开完整渲染树。
- events 表示图元自身或最近祖先上的配置，ancestor_events 保留更外层作用域。按钮在整图祖先上的配置不表示点击每个图元都会触发按钮。texts 是模板内部文本，context_texts 是直接同级且同组仅有一个模板时的上下文线索。其他文本独立保留。
- bbox 为 [x,y,宽,高]，采用根 SVG 用户坐标。嵌套 SVG 给出视口，文字只给锚点，曲线给首尾端点，不含描边和滤镜范围。CSS、复杂单位、字体、裁剪及 Canvas 最终点击热区未模拟。HTML 是白名单静态预览，过滤了脚本、交互、外部资源、样式表和部分元素，成对状态只显示 static。正式点击验收请打开前台原组件生成的 HTML。
- 图元按实例或原始 ID、状态和模板、事件键、几何信息、同类路径依次尝试唯一配对。无稳定 ID 时匹配属于推断，未配对的图元列为仅 A 或仅 B。建议业务层 g 添加稳定的 data-instance-id。事件优先按类型及键（ID、toggle 过滤值或按钮标题）对比。数组按下标对比，插行可能带来多条变化。binding 包含绑定位置变更。模板指纹能发现内部图形变化，不能证明像素一致。structure_changed 表示归一化结构签名变化，byte_identical 仅表示输入 SVG 字节相同。
- 同一份 JSON 经修改前后两版 Java 代码绘图，适合做回归比较。不同输入只适合描述差异。工具不判断业务正确性，不执行接口请求和点击。

## 测试

```bash
python -m unittest discover -v
```

若本机已安装 Node.js，可选执行 `node test_template.js` 验证模板替换和特殊字符处理。命令行调用流程见 [AI_USAGE.md](AI_USAGE.md)。
