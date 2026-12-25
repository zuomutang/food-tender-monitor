import os
import db,collector
if __name__=='__main__':
    if not (os.getenv('WECOM_WEBHOOK') or os.getenv('EMAIL_TO')):
        raise SystemExit('请先在私有仓库设置通知凭据')
    db.init_db()
    result=collector.collect_once()
    print(result['message'])
    conn=db.get_conn()
    conn.execute('PRAGMA wal_checkpoint(TRUNCATE)')
    conn.close()
    if not result['fetched'] or '邮件失败' in result['message'] or '邮件配置不完整' in result['message']:
        raise SystemExit(1)
