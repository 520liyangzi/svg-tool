# 供内网 CodeAgent 使用

在 svg_tool.py 所在目录执行。路径用引号。不需要读取整张 SVG 或完整导出 JSON。

1. 分别运行 `python svg_tool.py summary A.svg` 和 `python svg_tool.py summary B.svg`。核对画布、状态、缺标数、事件和告警。若只有一张图，跳过比较。
2. 先读问题单与已确认知识库，写出一个可证伪的预期。举例，器件的提示应展示输入数据中已确认的合并损耗。禁止根据实际代码反推预期后直接判通过。
3. 按问题选择查询。器件定位使用 `find A.svg --icon <模板名>`，提示使用 `events A.svg --type messageTip`，再按编号 `detail A.svg --id EV004`。表格使用 `tables A.svg --id EV001 --full --limit 1`，从绑定组向上找范围时用 `tree A.svg --id G011`。各命令前加 `python svg_tool.py`。只在需要检查协议编码时用 --raw。
4. 先运行 `python svg_tool.py diff A.svg B.svg --limit 3` 查看数量及影响范围。再用 --section、--kind、--keyword 过滤，--full 查看字段。more 为 true 时继续翻页。通过前后文件的 UID 与 path 分别核对，不能用同一 UID 跨文件定位。
5. 主动排查目标外变化。区分配置变化、图元位置变化和业务错误，区分模板数量与实际设备数量。属于不同原始数据的样例不得判定为回归。无唯一标识或有效证据时标为待确认。
6. 输出结论、来源文件、业务对象、定位路径、预期与实际、其他影响、未验证项。静态事件配置正常不能证明点击有效。需留档时运行 `python svg_tool.py diff A.svg B.svg -o diff.json --html diff.html`，不要把全量报告塞入上下文。
