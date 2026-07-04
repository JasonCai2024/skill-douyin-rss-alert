#!/usr/bin/env python3
"""
抖音新视频消息飞书推送脚本（定时批量任务模式）。
定时拉取关注抖音博主的 24 小时新发布的视频数据，并生成 ASR 转写文本摘要，
使用大模型归纳总结自媒体洞察后，以排版精美的卡片推送至飞书群机器人。
"""
import argparse
import sys
import os
import json
import time
import asyncio
from datetime import datetime, timezone
import httpx

# 基准目录为当前技能所在的根目录
skill_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

def load_env():
    # 手动解析技能根目录下的 .env 并加载到 os.environ 中
    env_file = os.path.join(skill_root, ".env")
    if os.path.exists(env_file):
        try:
            with open(env_file, "r", encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if line and not line.startswith("#") and "=" in line:
                        k, v = line.split("=", 1)
                        val = v.strip().strip("'").strip('"')
                        os.environ[k.strip()] = val
        except Exception as e:
            print(f"警告: 读取 .env 文件失败: {e}")

def get_config():
    # 从 subscribed_bloggers.json 读取订阅博主和 Webhook
    config_file = os.path.join(skill_root, "subscribed_bloggers.json")
    webhook_url = os.environ.get("FEISHU_WEBHOOK_URL")
    bloggers = []
    
    if os.path.exists(config_file):
        try:
            with open(config_file, "r", encoding="utf-8") as f:
                sub_config = json.load(f)
                if not webhook_url:
                    webhook_url = sub_config.get("webhook_url")
                bloggers = sub_config.get("bloggers") or []
        except Exception as e:
            print(f"警告: 读取配置文件 subscribed_bloggers.json 失败: {e}")
            
    return webhook_url, bloggers

async def fetch_douyin_videos(blogger_url: str) -> list:
    api_url = os.environ.get("SERVICEHUB_API_URL", "https://www.ccailab.top")
    url = f"{api_url}/api/video/douyin-data"
    payload = {
        "username": os.environ.get("SERVICEHUB_USERNAME"),
        "passtoken": os.environ.get("SERVICEHUB_PASSTOKEN"),
        "raw_url_inputs": blogger_url,
        "url_type": "homepage",
        "url_process_type": "update",
        "page_turns": 1
    }
    
    print(f"正在抓取博主新视频列表: {blogger_url}")
    async with httpx.AsyncClient(timeout=120.0) as client:
        resp = await client.post(url, json=payload)
        if resp.status_code != 200:
            print(f"请求博主视频失败: 状态码={resp.status_code}, 内容={resp.text[:500]}")
            resp.raise_for_status()
        res_json = resp.json()
        return res_json.get("videos") or []

async def fetch_video_asr_originals(aweme_ids: list) -> bool:
    if not aweme_ids:
        return True
        
    api_url = os.environ.get("SERVICEHUB_API_URL", "https://www.ccailab.top")
    url = f"{api_url}/api/video/douyin-text-ori"
    payload = {
        "username": os.environ.get("SERVICEHUB_USERNAME"),
        "passtoken": os.environ.get("SERVICEHUB_PASSTOKEN"),
        "aweme_ids": aweme_ids
    }
    
    print(f"正在批量获取/生成 ASR 原始文案，视频 ID 列表: {aweme_ids}")
    async with httpx.AsyncClient(timeout=600.0) as client:
        resp = await client.post(url, json=payload)
        if resp.status_code != 200:
            print(f"批量获取 ASR 原始文案失败: 状态码={resp.status_code}, 内容={resp.text[:500]}")
            return False
        return True

async def fetch_video_asr_summaries(aweme_ids: list) -> dict:
    if not aweme_ids:
        return {}
        
    # 首先调用 original text ASR 处理接口，生成或加载音频转写
    await fetch_video_asr_originals(aweme_ids)
        
    api_url = os.environ.get("SERVICEHUB_API_URL", "https://www.ccailab.top")
    url = f"{api_url}/api/video/douyin-text-sum"
    payload = {
        "username": os.environ.get("SERVICEHUB_USERNAME"),
        "passtoken": os.environ.get("SERVICEHUB_PASSTOKEN"),
        "aweme_ids": aweme_ids
    }
    
    print(f"正在批量获取 ASR 转写总结，视频 ID 列表: {aweme_ids}")
    async with httpx.AsyncClient(timeout=300.0) as client:
        resp = await client.post(url, json=payload)
        if resp.status_code != 200:
            print(f"批量获取 ASR 失败: 状态码={resp.status_code}, 内容={resp.text[:500]}")
            resp.raise_for_status()
            
        res_json = resp.json()
        results_list = res_json.get("data", {}).get("results") or []
        
        # 将结果映射为 dict {aweme_id: video_text_sum}
        asr_map = {}
        for item in results_list:
            aweme_id = item.get("aweme_id")
            if aweme_id and item.get("success"):
                asr_map[aweme_id] = item.get("video_text_sum") or ""
        return asr_map

def normalize_video(v, default_blogger_name):
    # 提取博主昵称，优先使用视频的作者信息
    author_info = v.get("author") or {}
    nickname = ""
    if isinstance(author_info, dict):
        nickname = author_info.get("nickname") or ""
    if not nickname:
        nickname = v.get("nickname") or default_blogger_name
        
    c_time = v.get("create_time", 0)
    try:
        c_time = int(c_time)
    except Exception:
        c_time = 0
        
    publish_date = v.get("conv_create_time") or ""
    if not publish_date and c_time:
        try:
            publish_date = datetime.fromtimestamp(c_time).strftime("%Y-%m-%d %H:%M:%S")
        except Exception:
            publish_date = "未知日期"
    if not publish_date:
        publish_date = "未知日期"
        
    return {
        "blogger": nickname,
        "aweme_id": str(v.get("aweme_id") or ""),
        "desc": v.get("desc") or v.get("title") or "无标题描述",
        "digg_count": int(v.get("digg_count") or 0),
        "comment_count": int(v.get("comment_count") or 0),
        "collect_count": int(v.get("collect_count") or 0),
        "share_count": int(v.get("share_count") or 0),
        "share_url": v.get("share_url") or "",
        "publish_date": publish_date,
        "create_time": c_time
    }

async def call_servicehub_llm(prompt: str, system_prompt: str) -> str:
    username = os.environ.get("SERVICEHUB_USERNAME")
    passtoken = os.environ.get("SERVICEHUB_PASSTOKEN")
    api_url = os.environ.get("SERVICEHUB_API_URL", "https://www.ccailab.top")
    
    url = f"{api_url}/api/llm/paid-rotation"
    payload = {
        "username": username,
        "passtoken": passtoken,
        "user_prompt": prompt,
        "system_prompt": system_prompt,
        "provider": "minimax",
        "model": "MiniMax-M2.7-highspeed"
    }
    
    print(f"正在通过 ServiceHub 代理接口调用 MiniMax 模型...")
    async with httpx.AsyncClient(timeout=150.0) as client:
        resp = await client.post(url, json=payload)
        if resp.status_code != 200:
            print(f"ServiceHub LLM 代理调用失败: 状态码={resp.status_code}, 内容={resp.text[:500]}")
            resp.raise_for_status()
            
        res_json = resp.json()
        content = res_json.get("data", {}).get("processed_text") or ""
        # 过滤掉可能混入的 <think>...</think> 标签内容
        if "<think>" in content and "</think>" in content:
            content = content.split("</think>")[-1].strip()
        return content

async def generate_agg_summary(videos: list) -> str:
    formatted_videos = []
    for idx, v in enumerate(videos):
        desc = v.get("desc") or "无标题描述"
        asr_sum = v.get("video_text_sum") or "无语音转写摘要"
        formatted_videos.append(
            f"[{idx+1}] 博主 @{v['blogger']} 于 {v.get('publish_date')} 发布：\n"
            f"视频描述: {desc}\n"
            f"语音内容摘要: {asr_sum}\n"
            f"互动数据: 点赞 {v.get('digg_count', 0)} | 评论 {v.get('comment_count', 0)} | 收藏 {v.get('collect_count', 0)}\n"
        )
    videos_text = "\n".join(formatted_videos)
    
    prompt = (
        "你是一个资深的宏观经济研究员与 A 股投资策略分析师。请阅读以下关注的政经抖音账号（如央视新闻等）在过去24小时内发布的新视频数据（包含标题、语音内容摘要和互动数据），撰写一份精炼且有启发性的中文政经与投资动态简报。\n"
        "分析与总结要求：\n"
        "1. 必须且只能使用以下固定的 Markdown 标题格式进行输出，切忌多余的客套话或废话：\n"
        "   ### 🔍 政策与经济动向\n"
        "   （在此段归纳总结近期国家发布的核心政策、宏观经济走向、地方产业动向或行业监管变化，只提炼对宏观及行业有重大影响的信息）\n\n"
        "   ### 📈 投资线索与 A 股机会\n"
        "   （在此段基于上述政经动向，客观推演其可能对 A 股哪些板块、题材、概念股或行业产业链产生潜在影响，指出值得关注的行业线索或市场预期变化）\n\n"
        "2. 必须直接输出 Markdown 内容，绝对不能包含 <think> 标签、任何思维链或思考过程的文字。\n"
        "3. 站在投资者的视角，只关注宏观、政策及产业趋势，不要进行任何自媒体运营或创作者角度 of 分析。\n\n"
        f"以下是全部新发布的视频数据：\n{videos_text}"
    )
    
    system_prompt = "你是一个宏观经济与A股策略分析研究助手，生成简洁明了的中文政经动态分析与板块机会提示。"
    
    try:
        return await call_servicehub_llm(prompt, system_prompt)
    except Exception as e:
        print(f"通过 ServiceHub LLM 代理生成总结发生异常: {e}")
        return f"❌ 生成中文总结简报时发生异常: {e}"

def build_feishu_card(summary: str, videos: list) -> dict:
    elements = [
        {
            "tag": "div",
            "text": {
                "tag": "lark_md",
                "content": f"💡 **AI 简报中文总结 (AI Summary)**:\n\n{summary}"
            }
        },
        {"tag": "hr"},
        {
            "tag": "div",
            "text": {
                "tag": "lark_md",
                "content": "📋 **最新视频明细 (Video Details)**"
            }
        },
        {"tag": "hr"}
    ]
    
    # 按照博主分组视频
    blogger_groups = {}
    for v in videos:
        b_name = v["blogger"]
        if b_name not in blogger_groups:
            blogger_groups[b_name] = []
        blogger_groups[b_name].append(v)
        
    # 按照视频数量降序排列博主
    sorted_bloggers = sorted(blogger_groups.items(), key=lambda x: len(x[1]), reverse=True)
    
    # 限制明细最多展示 10 条视频以防超出卡片大小限制
    display_limit = 10
    displayed_count = 0
    
    medals = ["🥇", "🥈", "🥉"]
    for idx, (b_name, v_list) in enumerate(sorted_bloggers):
        if displayed_count >= display_limit:
            break
            
        medal = medals[idx] if idx < 3 else "🏅"
        elements.append({
            "tag": "div",
            "text": {
                "tag": "lark_md",
                "content": f"**{medal} @{b_name} ({len(v_list)} posts)**"
            }
        })
        
        for v in v_list:
            if displayed_count >= display_limit:
                break
                
            desc = v.get("desc") or "无标题描述"
            if len(desc) > 150:
                desc = desc[:150] + "..."
            publish_date = v.get("publish_date") or ""
            if len(publish_date) >= 10:
                publish_date = publish_date[5:10]
            
            asr_sum = v.get("video_text_sum") or "无语音摘要"
            if len(asr_sum) > 200:
                asr_sum = asr_sum[:200] + "..."
                
            stats = f"👍 {v.get('digg_count', 0):,} | 💬 {v.get('comment_count', 0):,} | ⭐ {v.get('collect_count', 0):,} | 🔗 {v.get('share_count', 0):,}"
            
            content_md = (
                f"- **{publish_date}**: {desc}\n"
                f"  📊 {stats}\n"
                f"  *💡 内容摘要*: {asr_sum}"
            )
            
            elements.append({
                "tag": "div",
                "text": {
                    "tag": "lark_md",
                    "content": content_md
                }
            })
            
            # 原文查看按钮
            share_url = v.get("share_url")
            if share_url:
                elements.append({
                    "tag": "action",
                    "actions": [
                        {
                            "tag": "button",
                            "text": {"tag": "plain_text", "content": "🔗 查看视频"},
                            "type": "default",
                            "url": share_url
                        }
                    ]
                })
            elements.append({"tag": "hr"})
            displayed_count += 1
            
    if displayed_count < len(videos):
        elements.append({
            "tag": "div",
            "text": {
                "tag": "lark_md",
                "content": f"💡 *注：本日共计 {len(videos)} 个视频，因卡片长度限制，明细中已隐藏剩余 {len(videos) - displayed_count} 个。*"
            }
        })
    elif elements and elements[-1].get("tag") == "hr":
        elements.pop()
        
    return {
        "msg_type": "interactive",
        "card": {
            "config": {"wide_screen_mode": True},
            "header": {
                "title": {"tag": "plain_text", "content": "🎬 抖音政经与投资动态日报 (24h动态汇总)"},
                "template": "carmine"
            },
            "elements": elements
        }
    }

def save_local_briefing(summary: str, videos: list):
    # 将日志文档存档到“量化投资\热点新闻”目录下（跨平台适配 WSL 和 Windows）
    if sys.platform.startswith("linux") or os.name == "posix":
        briefing_dir = "/mnt/e/BaiduSyncdisk/WorkSpace/量化投资/热点新闻"
    else:
        briefing_dir = r"E:\BaiduSyncdisk\WorkSpace\量化投资\热点新闻"
    # 同时在技能本身的 briefings 目录下做一份备份存档，使智能体能够在其技能工作空间中获取到内容并做提问依据
    wsl_briefing_dir = os.path.join(skill_root, "briefings")
    
    date_str = datetime.now().strftime("%Y%m%d")
    formatted_date = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    
    md_content = []
    md_content.append(f"# 🎬 抖音政经与投资动态日报 (24h动态汇总)\n\n")
    md_content.append(f"**生成时间**: {formatted_date} | **样本总量**: {len(videos)}条视频\n\n")
    md_content.append(f"## 💡 政策走向与投资动态总结\n\n{summary}\n\n")
    md_content.append(f"---\n\n## 📋 视频明细\n\n")
    
    # 按照博主分组视频
    blogger_groups = {}
    for v in videos:
        b_name = v["blogger"]
        if b_name not in blogger_groups:
            blogger_groups[b_name] = []
        blogger_groups[b_name].append(v)
        
    # 按照视频数量降序排列博主
    sorted_bloggers = sorted(blogger_groups.items(), key=lambda x: len(x[1]), reverse=True)
    
    medals = ["🥇", "🥈", "🥉"]
    for idx, (b_name, v_list) in enumerate(sorted_bloggers):
        medal = medals[idx] if idx < 3 else "🏅"
        md_content.append(f"### {medal} @{b_name} ({len(v_list)} posts)\n\n")
        for v in v_list:
            desc = v.get("desc") or "无标题描述"
            publish_date = v.get("publish_date") or ""
            if len(publish_date) >= 10:
                publish_date = publish_date[5:10]
            asr_sum = v.get("video_text_sum") or "无语音摘要"
            stats = f"点赞 {v.get('digg_count', 0):,} / 评论 {v.get('comment_count', 0):,} / 收藏 {v.get('collect_count', 0):,} / 分享 {v.get('share_count', 0):,}"
            share_url = v.get("share_url")
            
            md_content.append(f"- {publish_date}: {desc} — {stats}\n")
            md_content.append(f"  *💡 内容摘要*: {asr_sum}\n")
            if share_url:
                md_content.append(f"  [🔗 查看视频]({share_url})\n")
            md_content.append("\n")
        md_content.append("---\n\n")
        
    if md_content and md_content[-1] == "---\n\n":
        md_content.pop()
        
    full_text = "".join(md_content)
    
    # 1. 尝试存档至 Windows 端的 BaiduSyncdisk
    try:
        os.makedirs(briefing_dir, exist_ok=True)
        briefing_file = os.path.join(briefing_dir, f"政经与投资动态日报_经济与政策趋势_{date_str}.md")
        with open(briefing_file, "w", encoding="utf-8") as f:
            f.write(full_text)
        print(f"本地日报存档成功 (Sync Disk): {briefing_file}")
    except Exception as e:
        print(f"本地日报存档失败 (Sync Disk): {e}")

    # 2. 尝试存档至 Linux 端的 OpenClaw workspace/briefings/
    try:
        os.makedirs(wsl_briefing_dir, exist_ok=True)
        wsl_file = os.path.join(wsl_briefing_dir, f"briefing_douyin_{date_str}.md")
        with open(wsl_file, "w", encoding="utf-8") as f:
            f.write(full_text)
        print(f"本地日报存档成功 (OpenClaw Briefings): {wsl_file}")
    except Exception as e:
        # 在 Windows 上单独调试时此路径可能不存在，仅作为警告
        pass

async def send_to_feishu(webhook_url: str, card: dict):
    print(f"正在发送消息到飞书机器人: {webhook_url}")
    async with httpx.AsyncClient() as client:
        resp = await client.post(webhook_url, json=card, timeout=30.0)
        data = resp.json() if resp.content else {}
        if resp.status_code != 200 or data.get("code") != 0:
            raise RuntimeError(f"飞书推送失败: status={resp.status_code}, body={data}")
        print("发送成功！")

async def run_cron_batch():
    load_env()
    webhook_url, bloggers = get_config()
    
    if not webhook_url:
        print("错误: 未配置飞书 webhook_url (请指定环境变量 FEISHU_WEBHOOK_URL 或在配置文件中配置)")
        sys.exit(1)
        
    print(f"开始批量获取关注抖音博主最近 24 小时新视频，订阅博主数量: {len(bloggers)}")
    
    all_recent_videos = []
    threshold_time = time.time() - 86400
    
    # 1. 抓取各博主的新视频列表
    for blogger_item in bloggers:
        name = blogger_item.get("name")
        url = blogger_item.get("url")
        if not url:
            continue
        try:
            videos = await fetch_douyin_videos(url)
            blogger_name = name or url
            
            # 根据创建时间过滤过去 24 小时的视频
            recent_v = []
            for v in videos:
                norm_v = normalize_video(v, blogger_name)
                c_time = norm_v["create_time"]
                if c_time >= threshold_time:
                    recent_v.append(norm_v)
                    
            print(f"博主 [{blogger_name}] 过去 24 小时内发布了 {len(recent_v)} 个新视频。")
            all_recent_videos.extend(recent_v)
        except Exception as e:
            print(f"抓取博主 [{name}] 视频失败: {e}")
            
    if not all_recent_videos:
        print("所有关注博主在最近 24 小时内均未发布新视频，跳过推送。")
        return
        
    # 2. 批量拉取新视频的 ASR 摘要
    aweme_ids = [v["aweme_id"] for v in all_recent_videos if v.get("aweme_id")]
    try:
        asr_summaries = await fetch_video_asr_summaries(aweme_ids)
        # 将 ASR 摘要回填至视频列表中
        for v in all_recent_videos:
            a_id = v.get("aweme_id")
            if a_id in asr_summaries:
                v["video_text_sum"] = asr_summaries[a_id]
            else:
                v["video_text_sum"] = "无语音内容"
    except Exception as e:
        print(f"批量获取 ASR 摘要失败: {e}，将使用描述信息代替。")
        for v in all_recent_videos:
            v["video_text_sum"] = "获取转写失败"
            
    # 3. 产生宏观总结简报
    print("开始生成 AI 中文大模型汇总报告...")
    summary = await generate_agg_summary(all_recent_videos)
    
    # 4. 组装并发送飞书卡片
    print("AI 总结生成成功，正在发送飞书群聊卡片...")
    card = build_feishu_card(summary, all_recent_videos)
    await send_to_feishu(webhook_url, card)
    
    # 5. 保存本地文档存档
    save_local_briefing(summary, all_recent_videos)

async def main_async():
    load_env()
    parser = argparse.ArgumentParser(description="抖音博主订阅与日报定时推送工具")
    parser.add_argument("--blogger", type=str, help="单个调试的抖音博主主页链接")
    parser.add_argument("--webhook", type=str, help="可选：指定的飞书机器人 webhook 链接")
    parser.add_argument("--cron-run", action="store_true", help="运行每日定时批量推送任务（读取 subscribed_bloggers.json）")
    
    args = parser.parse_args()
    
    if args.cron_run:
        await run_cron_batch()
        return
        
    if not args.blogger:
        parser.print_help()
        sys.exit(1)
        
    # 单独博主测试跑
    webhook_url = args.webhook or os.environ.get("FEISHU_WEBHOOK_URL")
    try:
        videos = await fetch_douyin_videos(args.blogger)
        if not videos:
            print("该博主未返回任何视频数据。")
            return
            
        print(f"成功抓取到该博主共计 {len(videos)} 条视频列表。")
        # 批量获取 ASR
        aweme_ids = [v["aweme_id"] for v in videos if v.get("aweme_id")][:3] # 限制前 3 条进行测试
        asr_summaries = await fetch_video_asr_summaries(aweme_ids)
        
        test_videos = []
        for v in videos[:3]:
            norm_v = normalize_video(v, "关注博主")
            a_id = norm_v["aweme_id"]
            norm_v["video_text_sum"] = asr_summaries.get(a_id) or "无转写"
            test_videos.append(norm_v)
            
        summary = await generate_agg_summary(test_videos)
        print("\n=== AI 宏观分析摘要 ===")
        print(summary)
        
        if webhook_url:
            card = build_feishu_card(summary, test_videos)
            await send_to_feishu(webhook_url, card)
            
        # 即使单博主测试也进行本地存档，便于调试和验证
        save_local_briefing(summary, test_videos)
            
    except Exception as e:
        print(f"执行单博主测试失败: {e}")
        sys.exit(1)

if __name__ == "__main__":
    asyncio.run(main_async())
