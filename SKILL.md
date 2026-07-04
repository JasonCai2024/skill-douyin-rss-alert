---
name: skill-douyin-rss-alert
description: 获取关注的抖音博主最新发布的视频信息并生成政策与投资机会分析简报发送到飞书
disable-model-invocation: true
user-invocable: true
argument-hint: [file-or-input]
---

# 🎬 抖音博主新视频订阅与政经投资日报

本技能负责获取订阅的抖音博主最新视频，并通过 ServiceHub 代理接口调用 MiniMax 模型进行宏观分析与板块机会提示，最终发送飞书消息及进行本地归档。

## Goal
监控指定的抖音博主账号主页，自动提炼过去 24 小时发布视频的 ASR 语音内容，形成专业的政策与 A 股投资分析简报并实现多端推送与备份。

## Required Inputs
1. **`subscribed_bloggers.json`**: 配置博主的主页 URL、昵称及飞书 Webhook 链接。
2. **`.env`**: 配置 `SERVICEHUB_API_URL`, `SERVICEHUB_USERNAME` 及 `SERVICEHUB_PASSTOKEN`。

## Workflow
1. **抓取数据**: 调用 `/api/video/douyin-data` 批量抓取最新视频；
2. **过滤视频**: 筛选出过去 24 小时内的视频；
3. **获取 ASR 文案与摘要**: 批量请求 `/api/video/douyin-text-ori` 生成 ASR，并调用 `/api/video/douyin-text-sum` 获取摘要；
4. **生成简报**: 调用 ServiceHub 付费轮转接口 `/api/llm/paid-rotation` 进行汇总；
5. **消息发送与本地归档**: 推送飞书交互式卡片，并自动保存 Markdown 日志至本地目录。

## Decision Rules
- 仅处理过去 24 小时内发布的视频。
- 总结报告必须以 A 股量化投资及政策分析为视角，绝对不包含任何自媒体创作者运营分析。
- 简报格式必须严格遵循 `### 🔍 政策与经济动向` 与 `### 📈 投资线索与 A 股机会` 双重段落模板。

## Output Requirements
- 飞书群聊推送：使用 Carmine 模板颜色的交互式消息卡片。
- 本地归档：将简报保存至 `E:\BaiduSyncdisk\WorkSpace\量化投资\热点新闻\` 目录。

## Validation
- 校验每条视频明细是否已完整获取到 ASR 摘要。
- 校验模型输出的简报是否带有未过滤的 `<think>` 或 `思维链` 标签。

## Fallback
- 若 ServiceHub 或 LLM 接口调用失败，脚本抛出异常报警，并降级至使用原始标题拼装发送。

## Examples
- 命令行运行：
  ```bash
  python3 scripts/send_douyin_alert.py --cron-run
  ```
