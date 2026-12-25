"""额外数据源、跨站项目标识与 PDF 文本读取。"""
import re,sys,subprocess
from datetime import date,timedelta
from urllib.parse import urljoin,urlsplit
from bs4 import BeautifulSoup
import requests

def number(item,text):
    value=item['title']+' '+text[:1200]
    m=re.search(r'平公资采\s*[〔【\[（(]?\s*(20\d\d)\s*[〕】\]）)]?\s*[-－]?\s*(\d+)\s*号',value)
    if not m:return ''
    lot=re.search(r'第?[一二三四五六七八九十0-9A-Za-z]+(?:标段|包)|(?:标段|包号)\s*[：:]?\s*[0-9A-Z]+',item['title'])
    repeat=re.search(r'[二三四五2-5]次|重新|重招',item['title'])
    return '平公资采'+m[1]+'-'+m[2]+(':'+lot[0] if lot else '')+(':'+repeat[0] if repeat else '')

def recent(rows,days):
    floor=date.today()-timedelta(days=days-1)
    result=[]
    for item in rows:
        try:
            if date.fromisoformat(item['publish_date'][:10])<floor:continue
        except (KeyError,ValueError,TypeError):pass
        result.append(item)
    return result

def national(fetch,section,label,n):
    url='https://www.ccgp.gov.cn/cggg/dfgg/'+section+'/'+('' if n==1 else f'index_{n-1}.htm')
    soup=BeautifulSoup(fetch(url).text,'html.parser')
    rows=[]
    for a in soup.select('a[href]'):
        link=urljoin(url,a['href'])
        u=urlsplit(link)
        m=re.search(r'/t(20\d{6})_(\d+)\.htm$',u.path)
        if not m or u.hostname!='www.ccgp.gov.cn' or not u.path.startswith('/cggg/dfgg/'+section+'/'):continue
        day=m[1]
        rows.append(dict(title=a.get('title') or a.get_text(strip=True),url=link,
          external_id=m[2],source='national',source_name='中国政府采购网·'+label,
          publish_date=f'{day[:4]}-{day[4:6]}-{day[6:]}',category_hint=label))
    return rows

def pdf_text(html,url):
    for a in BeautifulSoup(html,'html.parser').select('a[href]'):
        link=urljoin(url,a['href'])
        u=urlsplit(link)
        if not u.path.lower().endswith('.pdf') or u.scheme!='https' or u.netloc!=urlsplit(url).netloc:continue
        with requests.get(link,stream=True,timeout=8,allow_redirects=False) as r:
            r.raise_for_status()
            data=bytearray()
            for block in r.iter_content(65536):
                data.extend(block)
                if len(data)>6000000:raise ValueError('附件超过6MB')
        if not data.startswith(b'%PDF'):raise ValueError('附件未返回PDF')
        result=subprocess.run([sys.executable,'-I','-c',
            "import sys,io,pypdf; p=pypdf.PdfReader(io.BytesIO(sys.stdin.buffer.read())); sys.stdout.buffer.write((' '.join((p.pages[i].extract_text() or '')[:4000] for i in range(min(6,len(p.pages)))))[:18000].encode())"],
            input=data,capture_output=True,timeout=15,check=True)
        text=result.stdout.decode().strip()
        if not text:raise ValueError('无可提取文字')
        return ' 附件摘录 '+text
    return ''
