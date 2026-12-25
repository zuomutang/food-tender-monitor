"""公开列表补充渠道。遇到拒绝访问，停止该平台本轮请求。"""
import re,time,requests
from datetime import date,timedelta
from bs4 import BeautifulSoup
from urllib.parse import urljoin
HOST='https://www.hnzbcgxxw.com'
CITIES={'xuchang':'许昌','luohe':'漯河','nanyang':'南阳','luoyang':'洛阳','zhumadian':'驻马店','henan':'河南省'}
NEAR=['禹州市','襄城县','临颍县','舞阳县','方城县','南召县','汝阳县','伊川县','西平县','遂平县']
AREA=re.compile('平顶山|宝丰|叶县|郏县|鲁山|汝州|舞钢|卫东区|湛河区|平顶山市新华区|平顶山市石龙区|'+'|'.join(NEAR))
def parse(html):
    out=[]
    for li in BeautifulSoup(html,'html.parser').select('li.info_list_li'):
        a=li.find('a',href=True)
        dt=li.find('span')
        if not a or not dt:continue
        m=re.fullmatch(r'/list/detail/(\d+)\.html',a['href'])
        if not m:continue
        title=a.get_text(' ',strip=True)
        out.append(dict(source='portal',source_name='全国招标采购公共服务平台',title=title,
          external_id=m[1],publish_date=dt.get_text(strip=True),url=urljoin(HOST,a['href'])))
    return out

def portal(report):
    seen=set()
    for term in ['食材','食堂','职工餐','副食品','伙食物资','粮油','生鲜配送','餐饮原材料','肉类配送','蔬菜配送','机关食堂','医院食堂','养老院食堂','叶县','平顶山','营养餐','学生餐','配餐','供餐','食品原材料','膳食','主副食','学生奶','采购','变更','结果','其他公示']:
        try:
            section={'采购':4,'变更':6,'结果':5,'其他公示':10}.get(term)
            if section:
                r=requests.get(f'{HOST}/list/{section}.html',timeout=10)
            else:
                r=requests.post(HOST+'/search.html',data={'keywords':term},timeout=10)
            r.raise_for_status()
            rows=parse(r.content.decode('utf-8','replace'))
            if not rows:
                yield term,[],True
            else:
                report(f'全国平台·{term} 解析{len(rows)}条')
                selected=[]
                for row in rows:
                    if row['url'] in seen or not AREA.search(row['title']):continue
                    try: age=(date.today()-date.fromisoformat(row['publish_date'])).days
                    except ValueError:continue
                    if 0<=age<=30:
                        selected.append(row)
                        seen.add(row['url'])
                yield term,selected,False
            time.sleep(1)
        except requests.RequestException as exc:
            report(f'全国平台·{term}读取失败，暂停本轮该平台请求：{exc}')
            yield term,[],True
            return

def yexian(record):
    return dict(record,source='reference',source_name='乙方宝、采招网转载（人工补录，待核实）',
        url='https://www.yfbzb.com/inviteBid/detail/20261218_658680008.html',
        links=['https://www.bidcenter.com.cn/news-460815448-1.html',record['url']],
        note='平公资采202721号。转载显示文件获取至2027-01-11，响应截止2027-01-12 09:00。请核实官方更正及当前状态。')
