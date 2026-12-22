将可信、自包含的前台 HTML 命名为 `topology.html` 放在此目录，打开或刷新工具页时将自动加载。可以改用页面“上传模板”临时替换。模板应包含 `${topoData}`，例如如下写法。

```html
<script>
  const topoData = ${topoData};
</script>
```

工具包不包含业务模板，项目 .gitignore 已排除 `templates/topology.html`。本地模板的脚本只在预览框里启动，未安装模板时可先试用“加载示例”。
