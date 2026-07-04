# 🎬 skill-douyin-rss-alert

抖音政经与投资机会日报订阅技能。

## 1. 项目简介
本技能主要用于了解国家宏观政策、经济走向并寻找 A 股投资线索。系统每日自动抓取订阅抖音博主过去 24 小时发布视频的 ASR 语音内容，利用 LLM 进行专业投研分析，并通过飞书卡片及本地 Markdown 日志多端分发。

## 2. 业务流程图
```mermaid
graph TD
    A[定时触发 00:30] --> B[抓取订阅博主主页视频]
    B --> C[筛选 24h 内发布的视频]
    C --> D[批量请求后端 ASR 文字及语音摘要]
    D --> E[ServiceHub LLM 代理汇总投研简报]
    E --> F[发送 Carmine 主题色飞书卡片]
    E --> G[同步盘与 OpenClaw 备份双向归档]
```

## 3. 文件目录结构
```text
skill-douyin-rss-alert/
├─ .env.example              # 环境变量配置模板
├─ .gitignore                # Git 忽略配置
├─ SKILL.md                  # Claude Code 技能元数据规范
├─ README.md                 # 托管说明文档
├─ subscribed_bloggers.json  # 订阅的博主主页及 Webhook 链接
└─ scripts/
   └─ send_douyin_alert.py   # 定时分析执行脚本
```

## 4. 获取与安装
1. 克隆或导入本技能目录至 OpenClaw 技能工作空间。
2. 安装依赖：
   ```bash
   pip install httpx python-dotenv
   ```

## 5. 凭证安全与隔离规范
- 本技能严禁在任何脚本或配置文件中硬编码敏感 Key；
- 运行所需的凭据（`SERVICEHUB_PASSTOKEN` 等）必须隔离存放在 `.env` 中，该文件已由 `.gitignore` 自动忽略，以防意外泄露至 GitHub。

## 6. 核心设计决策
- **纯代理接入**：大模型（MiniMax）的调用走 ServiceHub 统一的付费轮转代理接口，将调用凭证收归到 ServiceHub 中，增强了多客户端复用技能时的易用性。
- **投研定位偏向**：摒弃常规自媒体运营、播放技巧视角的总结，全面转向政策风向提取与 A 股板块影响逻辑推演。
- **跨平台适配**：针对 WSL2 运行环境，支持自动将 Windows 宿主机 E 盘挂载路径解析，确保本地同步盘归档顺畅。
