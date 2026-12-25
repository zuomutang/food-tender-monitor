import json
import re
import time
from datetime import datetime
from urllib.parse import urljoin, urlparse, parse_qs

import requests
from bs4 import BeautifulSoup

import db
import analyst
import sources, reach, delivery, os

HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; PDSFoodTenderMonitor/1.0; +local-use)",
    "Accept": "text/html,application/xhtml+xml",
    "Accept-Language": "zh-CN,zh;q=0.9",
}

ZFCG_BASE = "https://pingdingshan.zfcg.henan.gov.cn"
YEXIAN_ZFCG_BASE = "https://pdsyx.zfcg.henan.gov.cn"
GGZY_BASE = "http://ggzy.pds.gov.cn"

REGIONS = ["新华区", "卫东区", "湛河区", "石龙区", "宝丰县", "叶县", "鲁山县", "郏县", "汝州市", "舞钢市"]
DEFAULT_KEYWORDS = [
    "校园餐", "供餐", "配餐", "学生餐", "营养改善计划", "食材", "食堂", "餐厅服务", "餐饮", "食品", "粮油", "大米", "面粉", "食用油",
    "蔬菜", "水果", "猪肉", "牛肉", "羊肉", "鸡肉", "鸭肉", "鸡蛋", "鸭蛋", "水产品",
    "鱼类", "海鲜", "调味品", "干货", "副食", "乳制品", "牛奶", "酸奶", "豆制品",
    "豆腐", "冻品", "营养餐", "团餐", "农产品", "农副产品", "食堂原材料", "食材配送",
]
DEFAULT_EXCLUDES = [
    "工程施工", "道路工程", "桥梁", "监理", "设计", "测绘", "保洁", "物业", "电梯",
    "车辆", "汽车", "软件", "信息化", "监控", "消防", "药品", "医疗器械", "印刷",
    "办公用品", "课桌", "图书", "肥料", "农药", "饲料", "装修", "广告", "垃圾",
    "污水处理", "管网", "路灯", "食品加工项目", "餐饮油烟",
]
STRONG_FOOD = {"食材", "食堂", "餐饮", "粮油", "大米", "面粉", "食用油", "蔬菜", "水果", "营养餐", "团餐", "食材配送"}
HARD_EXCLUDES = {"食品加工项目", "餐饮油烟", "工程施工", "道路工程", "污水处理", "管网工程"}

DATE_RE = re.compile(r"(20\d{2})[年./-](\d{1,2})[月./-](\d{1,2})日?(?:\s*(\d{1,2})[:：](\d{2}))?")
MONEY_RE = re.compile(r"(?:预算金额|最高限价|采购预算|项目预算)[：:\s]*([0-9,，.]+\s*万元|[0-9,，.]+\s*元)", re.I)


def clean_text(value):
    return re.sub(r"\s+", " ", value or "").strip()


def request_html(url, timeout=25):
    last_error = None
    for attempt, wait_seconds in enumerate((0, 2), start=1):
        if wait_seconds:
            time.sleep(wait_seconds)
        try:
            response = requests.get(url, headers=HEADERS, timeout=min(timeout,10))
            if response.status_code >= 500:
                last_error = RuntimeError(f"HTTP {response.status_code}: {url}")
                if attempt < 2:
                    continue
                response.raise_for_status()
            response.raise_for_status()
            if not response.encoding or response.encoding.lower() == "iso-8859-1":
                response.encoding = response.apparent_encoding or "utf-8"
            return response
        except (requests.Timeout, requests.ConnectionError) as exc:
            last_error = exc
            if attempt >= 2:
                raise
    raise last_error


def normalize_title(title):
    title = clean_text(title)
    title = re.sub(r"^[〖【]?平公资采[0-9]+号[〗】]?", "", title)
    title = re.sub(r"^【[^】]+】", "", title)
    title = re.sub(r"^\[平顶山市\]\s*", "", title)
    title = re.sub(r"\[政府采购意向公告\]\s*", "", title)
    title = re.sub(r"\s+", "", title)
    return title.lower()


def canonical_key(title):
    return normalize_title(title) or str(time.time())


def detect_region(text):
    for region in REGIONS + sources.NEAR:
        if region in text:
            return region
    if "平顶山" in text or "平顶山市" in text:
        return "平顶山市本级"
    return "待识别"


def detect_category(title):
    if any(k in title for k in ("废标","流标","终止公告","中止公告")):return "废标终止"
    if any(k in title for k in ("更正","变更","延期","澄清","补充公告")):
        return "变更公告"
    if "意向" in title:
        return "采购意向"
    if any(k in title for k in ["更正", "变更", "补充"]):
        return "变更公告"
    if any(k in title for k in ["废标", "终止", "流标"]):
        return "废标终止"
    if any(k in title for k in ["中标", "成交", "结果"]):
        return "结果公告"
    if "竞争性磋商" in title:
        return "竞争性磋商"
    if "竞争性谈判" in title:
        return "竞争性谈判"
    if "询价" in title:
        return "询价公告"
    if "招标" in title:
        return "招标公告"
    return "采购公告"


def matched_food(title, summary="", include=None, exclude=None):
    include = include or DEFAULT_KEYWORDS
    exclude = exclude or DEFAULT_EXCLUDES
    text = f"{title} {summary}"
    if set(include).issuperset({"食材","食堂","餐饮"}):
        include=list(dict.fromkeys(include+["膳食","餐料","主副食","食品原料","大宗食物","餐厅经营","营养改善","校外供餐","食物原料","伙食","鲜肉","生鲜","学生奶","食用农产品","职工餐","工作餐","餐饮原材料","伙食物资","生活物资配送","副食品","肉类","米面油","肉蛋奶","粮食采购","菜品配送","食物采购","食用菌","畜禽肉","速冻食品","水产冻货","调料","禽蛋","鲜奶","净菜","食堂物资","食品供应","食用农副产品"]))
    hits = [k for k in include if k and k in text]
    if not hits:
        return []
    if any(k in title for k in HARD_EXCLUDES):
        return []
    negative = [k for k in exclude if k and k in title]
    # 强食材词优先，避免“食堂设备”“餐饮物业”等误判。
    if negative and not any(k in title for k in STRONG_FOOD):
        return []
    return hits


def extract_detail_fields(text):
    text = clean_text(text)
    deadline=analyst.unique(analyst.moments(text)['bid'])
    budget = ""
    match = MONEY_RE.search(text)
    if match:
        budget = match.group(1).replace("，", ",")
    return deadline[:100], budget[:60]


def zfcg_detail_url(page_html, page_url):
    match = re.search(r'\$\.get\(\s*["\']([^"\']+)["\']', page_html)
    if not match:
        return None
    return urljoin(page_url, match.group(1))


def fetch_zfcg_detail(url, title, attachment=None):
    page = request_html(url)
    content_url = zfcg_detail_url(page.text, page.url)
    if content_url:
        if urlparse(content_url).hostname==urlparse(page.url).hostname:
            page = request_html(content_url)
    if attachment:
        return clean_text(BeautifulSoup(page.text,"html.parser").get_text(" ",strip=True)) + attachment(page)
    return clean_text(BeautifulSoup(page.text, "html.parser").get_text(" ", strip=True))


def parse_zfcg_list(page_no=1, base=ZFCG_BASE, channel="pingdingshan", source="zfcg", source_name="平顶山市政府采购网", scope=0):
    url = f"{base}/{channel}/list2?pageNo={page_no}&pageSize=30&bz={scope}&gglx=0"
    if scope:url+="&channelCode=0101"
    response = request_html(url)
    soup = BeautifulSoup(response.text, "html.parser")
    items = []
    for link in soup.find_all("a", href=True):
        href = link["href"]
        target=urlparse(urljoin(base,href))
        if target.scheme not in ("http","https") or not ((target.hostname or "").endswith(".zfcg.henan.gov.cn") or target.hostname=="zfcg.henan.gov.cn") or not target.path.endswith("/content") or "infoId" not in parse_qs(target.query):
            continue
        title = clean_text(link.get_text(" ", strip=True))
        if not title:
            continue
        li = link.find_parent("li")
        block = clean_text(li.get_text(" ", strip=True)) if li else ""
        date_match = re.search(r"(20\d{2}-\d{2}-\d{2}(?:\s+\d{2}:\d{2})?)", block)
        publish_date = date_match.group(1) if date_match else ""
        buyer = ""
        buyer_match = re.search(r"发布机构[：:]\s*(.*?)\s*浏览次数", block)
        if buyer_match:
            buyer = buyer_match.group(1).strip()
        full_url = urljoin(base, href)
        items.append({
            "source": source,
            "source_name": source_name,
            "external_id": parse_qs(urlparse(full_url).query).get("infoId", [full_url])[0],
            "title": title,
            "url": full_url,
            "publish_date": publish_date,
            "buyer": buyer,
        })
    return items


def parse_yexian_zfcg_list():
    return sum((parse_zfcg_list(
        page,
        base=YEXIAN_ZFCG_BASE,
        channel="pdsyx",
        source="yexian_zfcg",
        source_name="叶县政府采购网",
    ) for page in range(1, 6)), [])


def parse_ggzy_list(section, category):
    url = f"{GGZY_BASE}/{section}/index.jhtml"
    response = request_html(url)
    soup = BeautifulSoup(response.text, "html.parser")
    items = []
    for link in soup.find_all("a", href=True):
        href = link["href"]
        title = clean_text(link.get_text(" ", strip=True))
        if not title or f"/{section}/" not in href or not re.search(r"\d+\.jhtml", href):
            continue
        parent = link.find_parent(["li", "tr"])
        block = clean_text(parent.get_text(" ", strip=True)) if parent else ""
        date_match = re.search(r"(20\d{2}[-/]\d{2}[-/]\d{2})", block)
        full_url = urljoin(GGZY_BASE, href)
        items.append({
            "source": "ggzy",
            "source_name": "平顶山市公共资源交易中心",
            "external_id": re.search(r"(\d+)\.jhtml", href).group(1),
            "title": re.sub(r"^\[平顶山市\]\s*", "", title),
            "url": full_url,
            "publish_date": date_match.group(1).replace("/", "-") if date_match else "",
            "buyer": "",
            "category_hint": category,
        })
    return items


def upsert_item(item, summary="", include=None, exclude=None):
    hits = matched_food(item["title"], summary, include, exclude)
    if not hits:
        return "skipped", None
    deadline, budget = extract_detail_fields(summary)
    region = detect_region(f"{item['title']} {item.get('buyer','')} {summary[:1200]}")
    category = detect_category(item["title"])
    if category == "采购公告" and item.get("category_hint"):
        category = item["category_hint"]
    if category in analyst.CLOSED or category=="采购意向":deadline=""
    now = datetime.now().isoformat(timespec="seconds")
    key = canonical_key(item["title"])
    conn = db.get_conn()
    code=reach.number(item,summary)
    if category in analyst.CLOSED or category in ("变更公告","采购意向"):
        key+='|'+category+'|'+str(item.get("publish_date",""))[:10]+'|'+str(item.get("external_id",""))
    if code and category not in ("变更公告","采购意向","结果公告","废标终止"):
        prior=conn.execute("SELECT a.* FROM announcements a JOIN project_map p ON p.ann=a.id WHERE p.code=?",(code,)).fetchone()
    else:
        prior=None
        code=""
    if prior and prior["region"]!=region and all(r in REGIONS+sources.NEAR for r in (region,prior["region"])):
        code+=":"+region
        prior=conn.execute("SELECT a.* FROM announcements a JOIN project_map p ON p.ann=a.id WHERE p.code=?",(code,)).fetchone()
    row=prior or conn.execute("SELECT * FROM announcements WHERE canonical_key=?", (key,)).fetchone()
    if row and code:
        known=conn.execute("SELECT code FROM project_map WHERE ann=?",(row['id'],)).fetchone()
        if known and known[0]!=code and not prior:
            key+="|"+code
            row=conn.execute("SELECT * FROM announcements WHERE canonical_key=?",(key,)).fetchone()
    if row and code:
        conn.execute("INSERT OR IGNORE INTO project_map VALUES (?,?)",(code,row['id']))
        conn.commit()
    links=list(dict.fromkeys([item["url"], *item.get("links",[])]))
    if row:
        previous=json.loads(row["source_urls"] or "[]")
        links=list(dict.fromkeys(previous+links))
        if item["source"] in ("reference","portal") or item.get("partial"):
            if links!=previous:
                conn.execute("UPDATE announcements SET source_urls=? WHERE id=?", (json.dumps(links),row["id"]))
                conn.commit()
            conn.close()
            return "skipped",None
        conn.execute("UPDATE announcements SET source=?,url=?,external_id=? WHERE id=?", (item["source"],item["url"],item["external_id"],row["id"]))
        old_sources = json.loads(row["source_urls"] or "[]")
        new_sources = links
        if item["url"] not in new_sources:
            new_sources.append(item["url"])
        conn.execute("""
            UPDATE announcements SET source_name=?,region=?,category=?,buyer=?,publish_date=?,
            deadline=?,budget=?,summary=?,matched_keywords=?,source_urls=?,last_seen_at=? WHERE id=?
        """, (
            item["source_name"], region, category, item.get("buyer") or row["buyer"],
            item.get("publish_date") or row["publish_date"], deadline,
            budget or row["budget"], summary[:18000] or row["summary"], json.dumps(hits, ensure_ascii=False),
            json.dumps(new_sources, ensure_ascii=False), now, row["id"],
        ))
        conn.commit()
        conn.close()
        return "updated", row["id"]
    cur = conn.execute("""
        INSERT INTO announcements(canonical_key,source,source_name,external_id,title,url,region,category,
        buyer,publish_date,deadline,budget,summary,matched_keywords,source_urls,first_seen_at,last_seen_at)
        VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
    """, (
        key, item["source"], item["source_name"], item["external_id"], item["title"], item["url"], region,
        category, item.get("buyer", ""), item.get("publish_date", ""), deadline, budget, summary[:18000],
        json.dumps(hits, ensure_ascii=False), json.dumps(links, ensure_ascii=False), now, now,
    ))
    conn.commit()
    new_id = cur.lastrowid
    if code:
        conn.execute("INSERT OR IGNORE INTO project_map VALUES (?,?)",(code,new_id))
        conn.commit()
    conn.close()
    return "inserted", new_id


# 人工确认的重点公告：即使不在列表首页或暂时被列表遗漏，每天也会回访原文，避免错过状态变化。
PINNED_SOURCES = [
    {
        "source": "ggzy_pinned",
        "source_name": "平顶山市公共资源交易中心（叶县重点公告）",
        "external_id": "99220",
        "title": "叶县各级各类学校食堂食品原材料联合集中采购项目-征集公告",
        "url": "http://ggzy.pds.gov.cn/zfzbpdss/99220.jhtml?channelid=502",
        "publish_date": "2026-12-18",
        "buyer": "叶县育安餐饮服务有限公司",
        "category_hint": "采购公告",
    },
]


def collect_pinned_sources():
    items = []
    for item in PINNED_SOURCES:
        response = request_html(item["url"])
        items.append({**item, "html": response.text})
    return items


def collect_once(progress=None):
    settings = db.get_settings()
    include = json.loads(settings.get("keywords", "[]"))
    exclude = json.loads(settings.get("exclude_keywords", "[]"))
    run_id = db.start_run()
    fetched = inserted = updated = food_matches = 0
    messages = []
    new_ids = []
    failures = empty = detail_errors = skipped = push_errors = 0
    days=int(settings.get("lookback","7"))
    visited=set()
    denied=set()
    def note_access(exc,channel):
        if getattr(getattr(exc,"response",None),"status_code",None)==403 or "403" in str(exc):
            denied.add(channel)
            return True
        return False
    def attachment(page):
        nonlocal detail_errors
        if settings.get("pdf_enabled","1")!="1":return ""
        try:return reach.pdf_text(page.text,page.url)
        except Exception as exc:
            detail_errors+=1
            report("PDF未读取，保留正文："+type(exc).__name__)
            return ""
    def pages(loader=None,label="",**kwargs):
        nonlocal failures
        result = []
        for n in range(1,6):
            try:
                rows = loader(n) if loader else parse_zfcg_list(n, **kwargs)
                if not rows:
                    break
                fresh=reach.recent(rows,days)
                if not fresh:
                    report((label or kwargs.get("source_name","市采购网"))+"已到回查期限")
                    break
                result.extend(fresh)
                time.sleep(0.6)
            except Exception as exc:
                note_access(exc,label or kwargs.get('source_name','市采购网'))
                failures += 1
                report(f"{label or kwargs.get('source_name','市采购网')}第{n}页失败，保留已读数据：{exc}")
                break
        return result

    def report(message):
        if "403" in message and "全国平台" in message:denied.add("全国招标采购公共服务平台")
        messages.append(message)
        db.add_log("INFO", message)
        if progress:
            progress(message)

    jobs = [
        ("平顶山市政府采购网", pages),
        ("叶县政府采购网", lambda: pages(base=YEXIAN_ZFCG_BASE,channel="pdsyx",source="yexian_zfcg",source_name="叶县政府采购网")),
        ("公共资源交易中心-招标公告", lambda: parse_ggzy_list("zfzbpdss", "招标公告")),
        ("公共资源交易中心-变更公告", lambda: parse_ggzy_list("zfbcpdss", "变更公告")),
        ("公共资源交易中心-采购意向", lambda: parse_ggzy_list("zfcgxq", "采购意向")),
        ("叶县重点公告回访", collect_pinned_sources),
    ]
    def extra_jobs():
        nonlocal failures
        yield "叶县转载存档（非实时）",lambda:[sources.yexian(PINNED_SOURCES[0])]
        for term,rows,problem in sources.portal(report):
            if problem:
                failures+=1
                report(f"全国平台·{term}未取得有效列表")
            if rows:
                yield "全国平台·"+term,lambda rows=rows:rows
        yield from jobs
        for scope,label in [(1,"河南省级采购"),(2,"河南市县采购")]:
            yield label,lambda:pages(base="https://zfcg.henan.gov.cn",channel="henan",source="regional",source_name=label,scope=scope)
        for section,label in [("gkzb","招标公告"),("jzxcs","竞争性磋商"),("gzgg","变更公告"),("zbgg","结果公告"),("cjgg","结果公告"),("fblbgg","废标终止")]:
            yield "中国政府采购网·"+label,lambda:pages(lambda n:reach.national(request_html,section,label,n),label)
        for code,name in sources.CITIES.items():
            if code=="henan":continue
            yield name+"政府采购网",lambda code=code,name=name:pages(
                base="https://"+(code+"." if code!="henan" else "")+"zfcg.henan.gov.cn",
                channel=code,source="regional",source_name=name+"政府采购网")
    for source_name, loader in extra_jobs():
        try:
            report(f"开始读取：{source_name}")
            items = loader()
            if not items:
                empty += 1
                report(f"{source_name}未解析到列表，请核查来源")
            if source_name!="叶县转载存档（非实时）":
                fetched += len(items)
            report(f"{source_name}：读取 {len(items)} 条")
            for item in items:
                if item["url"] in visited:continue
                visited.add(item["url"])
                if item["source"] in ("national","regional") and not sources.AREA.search(item["title"]+" "+item.get("buyer","")):
                    skipped+=1
                    continue
                if not matched_food(item["title"], "", include, exclude) and (analyst.sector(item["title"],item.get("buyer"))=="其他或待识别" or not re.search("采购|供应|招标|遴选|征集|保障|后勤|服务|配送|餐厅|物资",item["title"])) and not re.search(
                    r"学校|小学|中学|高中|幼儿园|大学|学院|教育|校园|职专|学生|供餐|配餐|后勤|餐厅|生活保障|餐厨|干部职工|综合保障|餐饮服务|职工福利|物资供应", item["title"] + (item.get("buyer") or "")):
                    skipped += 1
                    continue
                try:
                    if item["source"] in ("portal","reference"):
                        summary=item.get("note","公开列表线索，尚未核实资格和截止时间。")
                    elif item["source"] in {"zfcg", "yexian_zfcg","regional"}:
                        summary = fetch_zfcg_detail(item["url"], item["title"], attachment)
                    elif item["source"]=="national":
                        page=request_html(item["url"])
                        soup=BeautifulSoup(page.text,"html.parser")
                        summary=clean_text((soup.select_one(".vF_detail_content") or soup).get_text(" ",strip=True))+attachment(page)
                    elif item.get("html"):
                        summary = clean_text(BeautifulSoup(item["html"], "html.parser").get_text(" ", strip=True))
                    else:
                        summary = clean_text(BeautifulSoup(request_html(item["url"]).text, "html.parser").get_text(" ", strip=True))
                    result, record_id = upsert_item(item, summary, include, exclude)
                    if result == "inserted":
                        if item["source"]!="reference":
                            inserted += 1
                            food_matches += 1
                            new_ids.append(record_id)
                        else:
                            report("已补录叶县历史线索，不作为今日新标推送")
                    elif result == "updated":
                        updated += 1
                        food_matches += 1
                except Exception as exc:
                    note_access(exc,source_name)
                    detail_errors += 1
                    if isinstance(exc,requests.RequestException) and matched_food(item["title"],"",include,exclude):
                        partial=dict(item,partial=True,source_name=item["source_name"]+"（仅标题）")
                        result,rid=upsert_item(partial,"详情未读取，待核实",include,exclude)
                        if result=="inserted":
                            inserted+=1
                            food_matches+=1
                            new_ids.append(rid)
                    db.add_log("WARNING", f"详情读取失败：{item['title']} | {exc}")
            time.sleep(0.4)
        except Exception as exc:
            failures += 1
            note_access(exc,source_name)
            report(f"{source_name}：采集失败（{exc}）")
            db.add_log("ERROR", f"{source_name} 采集失败：{exc}")

    notified = 0
    if os.getenv("WECOM_WEBHOOK"):
        settings.update(notify_enabled="1",wecom_webhook=os.environ["WECOM_WEBHOOK"])
    if settings.get("notify_enabled") == "1" and settings.get("wecom_webhook"):
        from notifier import send_wecom
        for record_id in new_ids:
            conn = db.get_conn()
            row = conn.execute("SELECT * FROM announcements WHERE id=?", (record_id,)).fetchone()
            conn.close()
            if row and send_wecom(dict(row), settings["wecom_webhook"]):
                conn = db.get_conn()
                conn.execute("UPDATE announcements SET notified=1 WHERE id=?", (record_id,))
                conn.commit()
                conn.close()
                notified += 1
                time.sleep(0.5)
            else:
                push_errors += 1
                report(f"企业微信发送失败，编号{record_id}，请检查机器人设置并手动补发")
    else:
        report("企业微信未配置或未启用，本次仅入库，不发送提醒。")

    message = f"读取 {fetched} 条，新增食材相关 {inserted} 条，更新 {updated} 条，发送 {notified} 条。"
    state = "采集异常" if not fetched else "部分异常" if failures or empty or detail_errors or push_errors else "完成"
    message = f"{state}｜来源请求失败{failures}，空列表{empty}，详情失败{detail_errors}，初筛跳过{skipped}，发送失败{push_errors}。"+message
    if failures or empty or detail_errors:
        message += "覆盖不完整，请人工复核。"
    if denied:message+=" 403受限渠道："+"、".join(sorted(denied))+"。请核对采购单位及其他公开来源。"
    mail=delivery.digest(settings,new_ids,message)
    if "失败" in mail or "不完整" in mail:state="部分异常" if fetched else "采集异常"
    message+=" "+mail
    report(message)
    db.finish_run(run_id, state, fetched, inserted, updated, food_matches, notified, "；".join(messages))
    return {"run_id": run_id, "fetched": fetched, "inserted": inserted, "updated": updated, "food_matches": food_matches, "notified": notified, "message": message}
