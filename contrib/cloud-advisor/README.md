# 可选云端推荐

本地推荐仍照常运行。需要第二种判断时，在网页上点击「获取云端推荐」。不启用也能使用原有功能；不会自动向模型发请求。

## 在采集版上试用

1. 下载 [v2026.12.14.2 的 jcc-helper-collect.zip](https://github.com/Liuwei103/jcc-helper-collect/releases/download/v2026.12.14.2/jcc-helper-collect.zip)，不要解压。将它放到本仓库根目录。
2. 在仓库根目录打开 PowerShell，使用 Python 3.12 执行：

   ```powershell
   py -3.12 .\contrib\cloud-advisor\apply.py .\jcc-helper-collect.zip .\jcc-cloud
   ```

   这个脚本只用标准库，离线校验发布包的 SHA-256，生成独立副本。版本不符或目标目录已存在时会停止。不会修改旧版，也不复制旧版的个人配置、截图和记录。
3. 退出同端口的旧服务，双击新目录中的 `启动.bat`，按原版流程启动。需要回退时退出新版，重新打开旧版即可。

## 使用

- 在「云端推荐 → 接口设置」选择 OpenAI、DeepSeek 或第三方兼容接口。填写模型 ID 和对应服务的 API Key。第三方需提供可信的公网 HTTPS 地址，例如 `https://example.com/v1`，不能包含密钥或查询参数。
- 默认使用 Chat Completions。OpenAI 和第三方还可以选 Responses。本扩展只解析非流式文本回复。
- 「测试连接」只发固定短句。「预览发送内容」锁定当时的局面，棋盘有变化时点「重新读取」。不预览则按点击推荐时的局面发送。结果标记快照时间；开始新一局会清除旧建议。
- 点击推荐会把文字摘要发送给所选模型服务，可能包含阶段、经济、英雄、商店、装备、候选强化、目标阵容和本地建议，不含截图、玩家名、聊天或原始 OCR。原版的本机采集、数据更新及统计查询逻辑不变。
- 本扩展不保存 API Key；刷新、切换服务商或修改地址后需要重新填写。测试和推荐都可能产生费用，请留意所选服务商的计费和数据保留政策。

## 维护与验证

仓库未包含发布包的应用源码，所以这里只提供新增模块及接入代码。`apply.py` 的 `integrate()` 展示了如何把两个 POST 路由接到 `server.py`、把卡片和静态资源接入 `web/index.html`，以及在 `web/app.js` 中发出新对局事件。维护者也可以直接把这些改动并入自己的源码树。

在生成的 `jcc-cloud` 目录运行以下离线测试。Python 测试使用原版运行环境，有 OpenSSL 命令时还会测试本机模拟 HTTPS 服务。摘要测试需 Node.js 20+，正常使用无需 Node.js。

```powershell
py -3.12 -m unittest -v test_cloud_advisor
node --test tests/test_cloud_web.cjs
```
