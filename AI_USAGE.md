# 供内网 CodeAgent 使用

按审核过的规则验收时，直接遵循 [topology-verify](skills/topology-verify/SKILL.md)。用户指定回显文件时，直接运行 `python -B skills/topology-verify/scripts/verify_case.py "<目录>" --sfp "<SFP 文件>" --optpath "<光路探测文件>"`，不要再猜文件类型。未指定的输入可省略对应参数，交给脚本自动识别。向用户询问本次要测的 BBP → RRU 配对、目标 SVG 和波长对规则，等待回答。用 `verify_case.py --resume TOKEN --pair P1 P4 F1` 仅验证所选范围。按实际回答替换编号，每对一个 `--pair`。其他支持 OTDR 的端口不计缺图。选中的图共用一份探测结果，预期链路只推导一次。依据两端 SFP 波长、用户确认的配对规则和知识库核对各图的连接器名称。

单独提供 DSP OPTPATHQUALITYDET 时，把文件路径直接交给脚本。业务事实只取本次解析 JSON 的 retCode、downlinkNodes、uplinkNodes、downlinkDiagnosis 和 uplinkDiagnosis，禁止从实图补预期。先按规则推导链路，再用 verify_svg.py 的摘要核对。仅有差异或规则所需字段缺失时才合并编号，使用同一快照一次补查。验收默认不查 Java，只有复杂坐标且已获许可时可以查看对应计算方法。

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
