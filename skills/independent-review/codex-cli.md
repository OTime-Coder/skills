# Codex CLI

运行 `codex exec --help` 确认支持 `--model`、`--ephemeral` 和 `--output-last-message`。选择本机已验证可用的模型 ID。

脚本从隔离目录启动新会话，以 `--add-dir` 提供目标仓库。默认继承本机权限。如果工作区明确要求构建及联网且本机默认为只读，可在获准范围内传入 `--codex-network`，选择允许联网的 workspace-write。该选项仅影响 Codex。

脚本关闭两种内置多代理功能，从启动信息读取模型和会话 ID，从独立输出文件取得最终回答。若版本不支持这些选项或启动信息缺失，先检查 CLI 版本。临时会话由 `--ephemeral` 管理，无需扫描或删除既有会话。
