import os,ssl,smtplib
from email.message import EmailMessage
import db

def config(settings):
    return {k:os.getenv(k) or settings.get(k,'') for k in ('SMTP_SERVER','SMTP_PORT','EMAIL_USER','EMAIL_PASS','EMAIL_TO')}

def send_digest(cfg,rows,summary):
    msg=EmailMessage()
    msg['From']=cfg['EMAIL_USER']
    msg['To']=cfg['EMAIL_TO']
    msg['Subject']=f"食材招标 | 新线索 {len(rows)} 条 · "+summary.split('｜')[0]
    blocks=[summary,'请核实原文、领文件期限和变更公告。']
    for r in rows:
        blocks.append(f"{r['category']} · {r['region']} · {r['title']}\n{r['source_name']} | {r['publish_date']} | 截止参考 {r['deadline'] or '待核实'}\n{r['url']}")
    msg.set_content('\n\n'.join(blocks))
    port=int(cfg['SMTP_PORT'] or 465)
    if port not in (465,587):raise ValueError('SMTP port')
    context=ssl.create_default_context()
    server=cfg['SMTP_SERVER']
    with (smtplib.SMTP_SSL(server,port,timeout=20,context=context) if port==465 else smtplib.SMTP(server,port,timeout=20)) as client:
        if port==587:client.starttls(context=context)
        client.login(cfg['EMAIL_USER'],cfg['EMAIL_PASS'])
        client.send_message(msg)

def digest(settings,ids,summary):
    cfg=config(settings)
    if not os.getenv('EMAIL_TO') and settings.get('mail_enabled')!='1':return '邮件未启用'
    if not all(cfg[k] for k in ('EMAIL_TO','EMAIL_USER','EMAIL_PASS','SMTP_SERVER')):return '邮件配置不完整'
    con=db.get_conn()
    try:
        con.executemany('INSERT OR IGNORE INTO mail_queue VALUES (?)',[(i,) for i in ids])
        con.commit()
        rows=con.execute('SELECT a.* FROM announcements a JOIN mail_queue m ON a.id=m.id ORDER BY a.publish_date DESC').fetchall()
        try:send_digest(cfg,rows,summary)
        except Exception as e:return '邮件失败，下轮重试（'+type(e).__name__+'）'
        con.execute('DELETE FROM mail_queue')
        con.commit()
        return f'邮件已提交，含{len(rows)}条'
    finally:con.close()
