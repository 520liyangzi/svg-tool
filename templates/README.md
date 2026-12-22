将可信、自包含的前台 HTML 命名为 `topology.html` 放在此目录，未上传过模板时会在打开或刷新工具页时自动加载。通过页面“上传模板”选择的文件会持久保存在本机，优先于此目录中的文件。回看历史记录时始终使用当前模板。移除上传模板后会恢复目录模板。模板应包含 `${topoData}`，例如如下写法。

```html
<script>
  const topoData = ${topoData};
</script>
```

工具包不包含业务模板，项目 .gitignore 已排除 `templates/topology.html`。本地模板的脚本只在预览框里启动，未安装模板时可先试用“加载示例”。
