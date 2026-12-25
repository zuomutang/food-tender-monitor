import requests


def build_message(item):
    keywords = item.get("matched_keywords", "[]")
    try:
        import json
        keywords = "、".join(json.loads(keywords))
    except Exception:
        keywords = str(keywords)
    lines = [
        f"**{item.get('category')} · 平顶山食材信息：{item['title']}**",
        f"> 来源：{item.get('source_name','')}（请核实）",
        f"> 地区：{item.get('region') or '待识别'}",
        f"> 类型：{item.get('category') or '采购公告'}",
        f"> 采购人：{item.get('buyer') or '以公告原文为准'}",
        f"> 发布日期：{item.get('publish_date') or '以公告原文为准'}",
        f"> 投标或响应截止参考：{item.get('deadline') or '请及时查看原文'}",
    ]
    if item.get("budget"):
        lines.append(f"> 预算：{item['budget']}")
    if keywords:
        lines.append(f"> 命中关键词：{keywords}")
    lines.append(f"> [查看信息来源]({item['url']})")
    lines.append("> 请以官方原文和招标文件为准。")
    return "\n".join(lines)


def send_wecom(item, webhook):
    if not webhook or not webhook.startswith("https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key="):
        return False
    payload = {"msgtype": "markdown", "markdown": {"content": build_message(item)[:3500]}}
    try:
        response = requests.post(webhook, json=payload, timeout=15, allow_redirects=False)
        data = response.json()
        return data.get("errcode") == 0
    except Exception:
        return False
