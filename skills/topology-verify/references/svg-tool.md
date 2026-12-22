# svg-tool 局部取证

S 为 SKILL.md 所在目录。独立安装时 T 为 S/scripts/svg_tool.py，工程内 T 为 S/../../svg_tool.py。F 为原图路径。示例中的编号、字段和偏移量按实际结果替换。Windows 可用 py -3。

## 补齐未读行

常规验收使用 scan.py 的 --batch。各表只输出一次列名，行数据共享 64 KiB 预算。超过预算时完整保留已返回的行，complete=false。只对带 next_offset 的表继续取，偏移量可能为 0。保持原图、分组和过滤范围不变，用表名作命令、fields 拼成逗号分隔的字段列表。按需一次补一类，输出过长时按 offset + returned 续读到 more=false。不要漏掉无父组的条目。

```bash
python -B "<T>" events "<F>" --offset 12 --limit 20 --fields uid,group_uid,owner,index,containing_icon,data,path
python -B "<T>" groups "<F>" --offset 80 --limit 100 --fields uid,parent,label,original_id,hidden,path
python -B "<T>" check "<F>" --offset 0 --full --limit 20
```

若外部工具截断了整段 JSON，不把残片当完整结果。可按类别或互不重叠的子树读取。旧版无 --batch 的预览默认每类 8 条，truncated 标出的字段也须补全。未读完的适用范围列待确认。

## 只补缺失的证据

```bash
python -B "<S>/scripts/scan.py" "<F>" --batch --group G006
python -B "<T>" events "<F>" --id E001 --fields uid,owner,type,key,path,data --limit 0
python -B "<T>" detail "<F>" --id EV001
python -B "<T>" detail "<F>" --id G002
python -B "<T>" tables "<F>" --id EV001 --full --limit 1
```

- 组按实际 g 嵌套，顶层 g 可能只是外壳。父组统计包含子组，不能累加。用 UID 或完整路径消歧，UID 只在同一文件内有效。局部查询可能漏掉组外祖先绑定，按图元 UID 从整图补查 events。
- instance 可继承自祖先。bbox 是视口或几何框，文本 anchor 并非字形边缘。geometry_only 只有几何证据。CSS 决定可见性、无尺寸或不支持的变换按证据不足处理。
- data 内嵌 SVG 和较长 data URI 由签名代替。仅需核对资源原文或编码时用 detail --id EV001 --raw，或 extract --group G002 --raw 读取小范围 XML。避免输出整图或无关长表。
