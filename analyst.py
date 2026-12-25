import re,json,os,io,zipfile,subprocess,sys
from datetime import date,datetime
import xml.etree.ElementTree as ET

DATE=re.compile(r'(20\d\d)\s*[年./-]\s*(\d{1,2})\s*[月./-]\s*(\d{1,2})\s*日?(?:\s*(上午|下午)?\s*(\d{1,2})\s*[:：时]\s*(\d{1,2})分?)?')
LABEL=re.compile(r'(?P<file>获取(?:采购|招标|磋商|征集|谈判)?文件|领取文件|报名|领购文件|文件获取|下载文件)|(?P<bid>(?:提交|递交)?(?:投标|响应|申请)(?:文件)?(?:递交|提交)?截止|递交(?:投标|响应)文件的截止|截止时间)|(?P<open>开标|开启(?:时间|响应文件)?)|(?P<ignore>发布(?:时间|日期)|公告期限|合同履行|项目概况|答疑|保证金|资格条件|采购人信息)')
CAMPUS=re.compile('学校|小学|中学|大学|高中|教育|幼儿园|学院|校园|营养餐|学生|职专')
SECTORS={
 '医疗卫生':'医院|卫生院|卫生服务|疾控|卫生健康|医疗|妇幼|血站',
 '养老福利':'养老|敬老院|福利院|福利中心|救助站|康养',
 '公安消防及监所':'公安|消防|监狱|看守所|拘留所|戒毒|警察|武警|监所',
 '学校教育':CAMPUS.pattern+'|初中|职业技术|技师学院',
 '机关单位':'机关|政府|管理局|街道办|办公室|委员会|人民法院|检察院|党校|税务|财政局|发改委|行政局|人社局|局食堂',
 '事业单位':'事业单位|服务中心|保障中心|研究所|研究院|图书馆|博物馆|文化馆|体育馆|管理中心|广播电视台|气象台|公路中心',
 '企业厂矿':'公司|集团|厂区|煤矿|厂食堂|企业|银行|电厂|矿业'}
def sector(title,buyer):
    for text in (title,buyer):
        for label,pattern in SECTORS.items():
            if re.search(pattern,text or ''):return label
    return '其他或待识别'
FOOD=re.compile('食材|食品原料|食品原材料|主副食|副食品|伙食|膳食|生鲜|肉类|冻品|粮油|米面|米油|大米|面粉|食用油|蔬菜|水产|禽蛋|猪肉|牛肉|鲜肉|调味品|鸡蛋|水果|奶制品|农副产品|肉蛋奶|餐料|食用农产品')
CLOSED={'结果公告','废标终止'}
CHECKS=['营业执照','食品经营许可证','食品生产许可证','食品安全管理体系认证','冷链运输','冷藏车','健康证','检测报告','同类业绩','食品经营备案','仓储']
TOPICS={'预算与限价':'预算金额|最高限价|采购预算','付款与结算':'账期|结算|支付方式|付款方式|货款','配送要求':'配送时间|配送频次|送达|冷链|配送范围','评分依据':'评分标准|评分细则|评审因素|加分','否决风险':'无效投标|废标|否决|不予受理|实质性要求','保证金':'保证金','供应商与结果':'中标供应商|成交供应商|中标金额|供应商名称','资质要求':'资格要求|特定资格|资格条件|须具备|必须提供'}
def moments(text):
    found={k:[] for k in ('file','bid','open')}
    text=re.sub(r'\s+',' ',text)
    labels=list(LABEL.finditer(text))
    for i,m in enumerate(labels):
        k=m.lastgroup
        if k=='ignore':continue
        if m[0]=='截止时间':
            if i and labels[i-1].lastgroup in ('file','bid','open') and m.start()-labels[i-1].end()<6:k=labels[i-1].lastgroup
            else:continue
        chunk=text[m.end():min(m.end()+110,labels[i+1].start() if i+1<len(labels) else len(text))]
        chunk=re.split('[。；;]',chunk)[0]
        opts=list(DATE.finditer(chunk))
        if not opts:continue
        if k=='bid' and len(opts)>1:continue
        if k=='file' and m[0]!='截止时间' and len(opts)==1 and not re.search('截至|截止|至|以前|之前|最迟',chunk):continue
        if k=='file' and len(opts)>1 and not re.search('至|到|—|~|－|-',chunk[opts[0].end():opts[1].start()]):continue
        hit=opts[1] if k=='file' and len(opts)>1 else opts[0]
        y,mo,d,half,h,minute=hit.groups()
        try:
            hour=int(h or 0)
            if half=='下午' and hour<12:hour+=12
            dt=datetime(int(y),int(mo),int(d),hour,int(minute or 0))
        except ValueError:continue
        value=dt.strftime('%Y-%m-%d %H:%M' if h else '%Y-%m-%d')
        found[k].append((value,text[m.start():m.end()+hit.end()]))
    for hit in DATE.finditer(text):
        if re.match(r'\s*(?:[（(]北京时间[）)])?前(?:提交|递交)(?:响应|投标)文件',text[hit.end():]):
            found['bid']+=moments('投标截止：'+hit[0])['bid']
    return found

def unique(entries):
    values={v for v,_ in entries}
    return next(iter(values)) if len(values)==1 else ''

def tokens(s):return [x for x in re.split(r'[,，、\s]+',s) if x]
def rank(title,region,category,deadline,profile):
    if category in CLOSED:return 0,'历史结果或终止'
    if category=='变更公告':return 98,'优先复核变更'
    if deadline and deadline[:10]<str(date.today()):return 0,'响应日期已过'
    reasons=[]
    score=10
    if FOOD.search(title):score+=35;reasons.append('食材品类')
    if re.search('食材|食品原材料|配送|营养餐|粮油|供餐|主副食|食堂|伙食|供应|采购|职工餐|工作餐',title):score+=25;reasons.append('供应')
    if any(x in title+region for x in tokens(profile.get('areas',''))):score+=15;reasons.append('配送区')
    if any(x in title for x in tokens(profile.get('goods',''))):score+=15;reasons.append('经营品类')
    return score,' · '.join(reasons) or '待核对'

def review(pages,profile):
    evidence={k:[] for k in ('file','bid','open')}
    topics={}
    docs=profile.get('docs',{})
    for page,body in pages:
        for k,hits in moments(body).items():
            evidence[k].extend((v,page,q) for v,q in hits)
        for key,rx in list(TOPICS.items())+[(k,re.escape(k)) for k in set(CHECKS+list(docs))]:
            if len(topics.get(key,[]))>=3:continue
            for m in re.finditer(rx,body):
                topics.setdefault(key,[]).append([page,body[max(0,m.start()-25):m.end()+95]])
                if len(topics[key])>=3:break
    cards=[]
    for key,items in topics.items():
        state=''
        if key not in TOPICS:
            exp=docs.get(key)
            if exp is None:state='未登记，请核对是否适用'
            elif not exp:state='已登记，有效期待确认'
            elif exp<str(date.today()):state='登记日期已过期'
            elif (date.fromisoformat(exp)-date.today()).days<=30:state='30 天内到期'
            else:state='已登记，核对证书范围'
        cards.append(dict(name=key,state=state,quotes=items))
    return dict(dates=evidence,cards=cards)

def readfile(name,data):
    if name.endswith('.pdf'):
        from pypdf import PdfReader
        pdf=PdfReader(io.BytesIO(data))
        if len(pdf.pages)>250:raise ValueError()
        return [(f'第 {i+1} 页',page.extract_text() or '') for i,page in enumerate(pdf.pages)]
    if name.endswith('.docx'):
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            if z.getinfo('word/document.xml').file_size>18000000:raise ValueError()
            root=ET.fromstring(z.read('word/document.xml'))
            return [(f'段落 {i+1}',''.join(t.text or '' for t in p.iterfind('.//{*}t'))) for i,p in enumerate(root.iterfind('.//{*}p'))]
    return [('文本',data.decode('utf-8-sig'))]

if __name__=='__main__':
    pages=readfile(sys.argv[1],sys.stdin.buffer.read())
    if sum(len(s) for _,s in pages)>1000000:raise ValueError()
    sys.stdout.buffer.write(json.dumps(pages,ensure_ascii=False).encode())

