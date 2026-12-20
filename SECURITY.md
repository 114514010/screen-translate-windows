# 安全说明（Windows 端）

| # | 风险 | 处理 | 位置 |
| --- | --- | --- | --- |
| 1 | 兜底下载只校验文件头 | 必须 sha256 精确匹配 release 资产，缺失即拒绝 | `stlxw/updater.py` `apply()` |
| 2 | zip 路径穿越 / 符号链接 | 逐个条目检查绝对路径、`..`、链接标志、总量上限 | `stlxw/updater.py` `_safe_extract()` |
| 3 | 任意跳转 == SSRF | 只允许 https，跳转目标限制在 GitHub 域名白名单 | `stlxw/host.py` `_host_ok()` |
| 4 | 本地 HTTP 无鉴权 | 只绑 127.0.0.1，必须 `X-Auth-Token`（随机 48 hex） | `stlxw/server.py` |
| 5 | 请求体打爆内存 | ≤64KB / ≤64 条 / 单条 ≤2000 字符 | `stlxw/server.py` |
| 6 | 反序列化 RCE | 只用 json，不碰 pickle | 全局 |
| 7 | 插件任意执行 | 只从 `%LOCALAPPDATA%\stlx\plugins` 加载，清单必填校验、hostApi 主版本匹配 | `stlxw/host.py` |
| 8 | 词表投毒 | 512KB / 4000 行 / 单行 400 字符上限 | `stlxw/glossary.py` |
| 9 | 审计记录原文 | 只记元数据，不含被翻译文本；256KB 滚动 | `stlxw/audit.py` |
| 10 | 更新后无法退回 | 保留上一版目录 + `prev.txt`，`rollback` 一条命令切回 | `stlxw/updater.py` |
