# 批量取证说明

V 为本技能 scripts/verify_svg.py 的绝对路径。TOKEN 为摘要首行的快照编号。只替换为本次输出中的真实编号。文件由 F1、F2 区分，编号在各自图内有效。

## 一个目录，多张图

用户已说明文件用途时，将文件名或绝对路径传给 `--sfp` 和 `--optpath`。相对路径以验图目录为基准。两份都指定后会跳过回显自动识别，其他文本、日志及 JSON 可以留在原处。继续验图和翻页时只使用对应快照，不再传文件参数。指定文件找不到时说明缺少的文件，不自动替换。只有未指定的输入需要按命令头、表头或文件名识别。

本机解析脚本由用户配置在工程 local/parse_sfp_mml.py，再运行安装程序。也可以用 sfp.json 替代 SFP 回显，格式如 `[{"port":"0-0-1-0","wavelength":1331,"supportOtdr":true}]`。缺少解析器且回显没有明确的三列时提示用户提供该脚本或结果，禁止从波长猜能力。

清单的 P 编号只表示 SFP 端口，F 编号只表示文件。向用户确认本次测试的 BBP → RRU 对应关系、目标 SVG 和波长对规则后再继续。若有 5 个支持端口而用户只选一对，应核图数为 1。无需配对其余端口。RRU 的支持标记不用于筛除对端。

```bash
python -B "<S>/scripts/verify_case.py" --resume TOKEN --pair P1 P4 F2 --pair P3 P5 F1
```

每个 `--pair` 依次传 BBP、RRU 和可选的图号。端口也可写完整的柜-框-槽-端口。用户只给一张图、一对端口时即核对此图。多个文件未指定图号时仅用已确认的 BBP 关联，匹配不唯一时让用户明确图号。结果按选定 BBP 统计，图号不重排。预期波长对始终按 BBP → RRU 排列，规则按用户说明和知识库确定，不默认两端同波长。多图共用探测结果与单张图里的“共用图线”相互独立。多图复用相同摘要行时，用当前图号补查。

同一张图可同时出现“合分波器或连接器”和“连接器”。先用本次选择的两端 SFP 波长和已审核规则定位适用节点，再逐个核对完整名称，不能做子串匹配或整图替换。“名称待确认”时按需一次查 `--only nodes,texts --fields kind,captionId,captionRefs,text,hidden`。图标名称、合分波器上的数字和隐藏文字均不能证明显示名称。

目录模式每页最多 3800 字节，PAGE 表示摘要分页，PARTIAL 表示单项节选。补查用下方同一套命令，多个文件一并给出图号，如 `F1:T001 F2:T003`。只有本轮范围内的图能补查。仅当本次目录内输入改变或快照失效时重新提取。

## 一次获取所需证据

在核对完整份摘要后，把疑点和缺字段去重合并。每次调用可混用节点、图元、事件、文字、分组及分类。多图时每个选择器都加 F1: 或 F2:。

```bash
python -B "<V>" --details TOKEN N02 N05 EV003 --only events --fields owner,data.id,data.toggleDesc.filterValue --max-bytes 3800
python -B "<V>" --details TOKEN F1:N02 F2:N03 --only icons,texts --fields dataIcon,templateSource,bbox,text,anchor --max-bytes 3800
python -B "<V>" --details TOKEN G002 --only groups --fields group.label,group.stats --max-bytes 3800
python -B "<V>" --details TOKEN events --only events --fields type,owner,data.messageTipDesc.defaultShow,data.toggleDesc.defaultActive --max-bytes 3800
```

- N 关联对应图元、文字、路径和节点级事件。查全局按钮直接用 EV 编号。G 可查分组及直属绑定，分组的 children 指向直属子对象。按名称不唯一时用 UID 或路径。跨层事件不能随意归给本组。
- 分类有 nodes、icons、texts、links、shapes、events、groups、checks、diagnostics。分类作选择器表示该类全部行，适合检查漏画、额外节点和整类规则。--only 指定返回分类，--fields 指定逗号分隔的字段路径。分类不同、字段不同仍可一次取并集。数组用数字下标。不存在的字段省略，显式 null 和 false 保留。
- 图上箭头看 links 的 `start,end,attrs.marker-start,attrs.marker-mid,attrs.marker-end`。线段方向本身不能证明箭头标记存在。
- 摘要中未见标签不能证明事件内没有相关字段。只有规则要求时才补查相应对象。内嵌 SVG 或较长 data URI 保留签名，无法验证其原文则列待确认。diagnostics 仅作实图核对。
- 首轮所有图共享 3800 字节。PARTIAL 表示节选，不能从未展示的行推断对象缺失。D01 等为图中弹窗表，只有规则要求时才查。补查始终带 --max-bytes 3800。补查仍超限或宿主只返回持久化文件时，列出未确认的部分并结束，不打开完整输出或快照文件。

## 范围和快照

- 仅用户明确指定分组时给首次命令加 --group G006 或完整路径。整图需覆盖所有适用层和组外内容。同组统计已含下级，不重复累加。现有快照已固定范围，补查无需再次指定。
- 快照保存 SVG 证据和源文件标识，目录模式还保存筛选后的清单或结果页，不保存原始回显。有效期 30 分钟。源文件变化、范围变化或过期时重新获取本轮摘要，禁止混用失效编号。
- 禁止临时文件时首轮加 --no-cache。目录模式此时没有快照，确认后改用原目录加 `--pair`，使用完整端口号。缺项列待确认。独立 SVG 模式无快照且确需补查时，保持输入与分组不变，用 --select N02,N05,EV003 合并为一次提取，可配 --only 和 --fields。不能对每个对象重跑。
