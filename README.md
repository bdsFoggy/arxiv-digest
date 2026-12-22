# arXiv 光子学与量子信息日报

检索 6 个学科，在本地匹配 115 个关键词、7 个主题，按 arXiv ID 跨学科去重。只有所有学科都完成，才向原有收件人发送日报。

## 日常运行和故障补查

- 定时任务使用 [arXiv 官方 RSS](https://info.arxiv.org/help/rss.html)。按美国东部时间核对公告日期，旧缓存不会被当成今天的结果。正常日报覆盖当天的 RSS 公告。邮件将 RSS 公告时间与历史记录的提交时间分开标注。
- 周末允许结构完整、日期正确的空频道。工作日空频道、达到 2000 条上限、首次运行、旧版迁移或公告日期出现缺口时，使用 [OAI-PMH](https://info.arxiv.org/help/oa/index.html) 的 arXivRaw 元数据补查。逐页保存令牌，直到没有下一页。旧的单页 Atom 回退已移除。
- 全新安装首次回溯 7 天。已有记录时，补查默认从 48 小时前开始。上次成功早于这个时间时，从上次成功再往前回溯 48 小时。未完成任务保留原补查起点。OAI 按元数据日期查询，再按版本提交时间过滤，发布延迟和索引延迟可能影响覆盖。补查结果可能与往期重叠。
- 每次只有一个连接，请求开始时间至少相隔 10 秒。HTTP 403 或 429 立即停止所有后续请求，冷却至少一小时，并遵守更长的 Retry-After。网络异常和部分服务端错误最多重试一次。详见 [arXiv 使用条款](https://info.arxiv.org/help/api/tou.html)。
- 同一公告日恢复时复用已完成的学科，跨日会刷新所有学科并合并未发送的结果。新加坡和北京时间每天计划在 13:37、16:17、19:27、22:07 执行，GitHub 可能延迟。已成功发送的本地日期或公告日期会跳过。

## GitHub Actions

进入 Actions → Arxiv Daily Digest → Run workflow，分支选 main。

| mode | 行为 |
|---|---|
| resume | 恢复检索，全部完成后发信，已发送则跳过 |
| preview | 完整检索并保存进度，不发信、不推进交付时间 |
| diagnose | 检查首个学科的 RSS，不发信 |

相关代码推送到 main 只触发预览，已发送或仍在冷却时跳过。推送和手动预览不会读取邮件凭据。定时运行和 resume 使用既有 SENDER_EMAIL、SENDER_PASSWORD。工作流使用同一并发组并需要 contents: write 以读写 arxiv-digest-state 分支。请保留此分支。

COMPLETE 表示检索已完成，预览不代表邮件已送达。COOLDOWN 表示等待限流解除，ALREADY_COMPLETE 表示已经交付，INCOMPLETE 表示需要后续恢复。后者不会发送不完整日报或推进交付时间。SMTP 失败保留检索进度。邮件发送与 GitHub 状态保存无法原子提交，若发信后保存失败，后续可能重复发送。诊断与状态备份见 Actions 的 Artifacts。

## 本地验证

```bash
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v
python arxiv_daily_digest_simple.py --source rss --dry-run
```

测试使用模拟响应。最后一条命令会访问 arXiv，并在本地保存进度和预览。另可显式选择 --source oai 或 --source api 进行独立诊断。
