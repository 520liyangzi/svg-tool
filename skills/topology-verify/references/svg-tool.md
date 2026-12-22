# svg-tool 局部取证

S 为 SKILL.md 所在目录。独立安装使用 S/scripts/svg_tool.py，随 svg-tool 工程运行时使用 S/../../svg_tool.py。T 代表所选脚本的绝对路径，F 代表实际图路径。均为 Python 标准库脚本，Windows 可用 py -3。替换示例编号，不要把输入内容拼成可执行命令。

## 分页与取证

scan 的 next_offset 是该分类第一条未读记录的偏移量。用同一张图、同一分组、不加新过滤条件，按同名命令从此偏移量继续。后续每次用 offset + returned 更新，直到 more=false。改变分组、类型或其他过滤条件时从 0 重查。truncated 字段需用 detail 或 --fields 补全。大图优先按组、按模板查询。

```bash
python -B "<T>" groups "<F>" --offset 8 --fields uid,parent,label,path,depth,stats
python -B "<T>" layers "<F>" --fields uid,label,path,stats
python -B "<S>/scripts/scan.py" "<F>" --group G006
python -B "<T>" icons "<F>" --group G006 --offset 8 --fields uid,instance,group_uid,icon,state,bbox,path,events,ancestor_events
python -B "<T>" texts "<F>" --fields uid,group_uid,anchor,text,path
python -B "<T>" links "<F>" --fields uid,source,target,evidence,start,end,path
python -B "<T>" shapes "<F>" --group G006 --fields uid,tag,bbox,path
python -B "<T>" check "<F>" --full --limit 10
```

- 组按实际 g 嵌套，顶层 g 可能只是外壳。groups 的 stats 含子组，direct 只统计直属项。不要将父子统计相加。按 UID 或完整路径消歧，不能将两个文件的相同 UID 视为同一对象。
- 图元的 instance 可能继承自祖先。bbox 是视口或几何框，文本 anchor 不是字形边缘。geometry_only 只有几何证据。无尺寸、CSS 决定可见性或解析不支持的变换，按证据不足处理。

## 事件

```bash
python -B "<T>" detail "<F>" --id E001
python -B "<T>" events "<F>" --id E001 --fields uid,owner,type,key,path
python -B "<T>" detail "<F>" --id EV001
python -B "<T>" detail "<F>" --id G002
python -B "<T>" tables "<F>" --id EV001 --full --limit 1
```

对图元查整图 events --id，避免 --group 漏掉组外祖先的绑定。由事件 owner 回到绑定组，查 data 的真实字段、目标及数组顺序。仅摘要缺字段不说明原文缺失。必要时对单个节点用 detail --id EV001 --raw，或 extract --group G002 --raw 读小范围 XML。避免输出整图、长表和内嵌资源。
