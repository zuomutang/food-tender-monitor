import os,tempfile,unittest
from pathlib import Path
from unittest.mock import patch,Mock
from datetime import date,timedelta
import db,collector as c,sources,delivery,reach,requests
class TestV3(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        old=db.DB_PATH
        self.addCleanup(setattr,db,'DB_PATH',old)
        db.DB_PATH=Path(temp.name)/'demo.db'
        db.init_db()
        self.y=sources.yexian(c.PINNED_SOURCES[0])
    def test_merge(self):
        a=c.upsert_item(self.y,self.y['note'])
        b=dict(self.y,source='regional',title='【平公资采202721号】叶县学校食堂食材采购',url='https://example.org/1')
        self.assertEqual(c.upsert_item(b,'采购食材'),('updated',a[1]))
        for more in ['变更公告','第二标段','二次招标']:
            self.assertEqual(c.upsert_item(dict(b,title=b['title']+more),'食材')[0],'inserted')
        db.init_db()
        conn=db.get_conn()
        self.assertEqual(conn.execute('select count(*) from announcements').fetchone()[0],4)
        conn.close()
    def test_number_conflict(self):
        c.upsert_item(self.y,self.y['note'])
        other=dict(self.y,title='禹州市中学食材配送',buyer='禹州市中学')
        self.assertEqual(c.upsert_item(other,self.y['note'])[0],'inserted')
    def test_pdf(self):
        from unittest.mock import MagicMock
        from pypdf import PdfWriter
        from pypdf.generic import NameObject,DecodedStreamObject,DictionaryObject
        import io
        w=PdfWriter()
        page=w.add_blank_page(300,300)
        font=DictionaryObject({NameObject('/Type'):NameObject('/Font'),NameObject('/Subtype'):NameObject('/Type1'),NameObject('/BaseFont'):NameObject('/Helvetica')})
        page[NameObject('/Resources')]=DictionaryObject({NameObject('/Font'):DictionaryObject({NameObject('/F1'):font})})
        stream=DecodedStreamObject()
        stream.set_data(b'BT /F1 12 Tf 20 80 Td (School food) Tj ET')
        page[NameObject('/Contents')]=stream
        out=io.BytesIO()
        w.write(out)
        with patch.object(requests,'get') as get:
            get.return_value.__enter__.return_value.iter_content.return_value=[out.getvalue()]
            self.assertIn('School food',reach.pdf_text('<a href="doc.pdf">file</a>','https://example.org/home'))
            self.assertFalse(reach.pdf_text('<a href="https://other.example.org/doc.pdf">file</a>','https://example.org/home'))
            self.assertEqual(get.call_count,1)
    def test_lists(self):
        with patch.object(c,'request_html',return_value=Mock(text='<li><a href="/henan/content?channelCode=A&infoId=3">叶县学校食材</a>2026-12-18</li>')) as fetch:
            for scope in (1,2):
                self.assertEqual(c.parse_zfcg_list(base='https://zfcg.henan.gov.cn',channel='henan',scope=scope)[0]['external_id'],'3')
                self.assertIn('bz='+str(scope),fetch.call_args.args[0])
        f=Mock(return_value=Mock(text='<li><a href="./202612/t20261218_1234.htm">叶县学校食材</a></li>'))
        self.assertEqual(reach.national(f,'gkzb','招标公告',1)[0]['publish_date'],'2026-12-18')
        self.assertFalse(reach.recent([dict(publish_date=str(date.today()-timedelta(days=8)))],7))
    def test_mail_retry(self):
        pk=c.upsert_item(self.y,self.y['note'])[1]
        cfg=dict(mail_enabled='1',EMAIL_TO='a',EMAIL_USER='b',SMTP_SERVER='c',EMAIL_PASS='d')
        with patch.object(delivery,'send_digest',side_effect=OSError):
            self.assertIn('失败',delivery.digest(cfg,[pk],'test'))
        with patch.object(delivery,'send_digest') as send:
            delivery.digest(cfg,[],'ok')
            self.assertEqual(len(send.call_args.args[1]),1)
            delivery.digest(cfg,[],'ok')
            self.assertEqual(len(send.call_args.args[1]),0)
    def test_offline(self):
        item=dict(source='portal',source_name='全国平台',external_id='77',title='禹州市中学食材配送',url='https://example.org')
        with patch.object(sources,'portal',return_value=[('食材',[item],False)]),patch.object(c,'request_html',side_effect=requests.HTTPError('403')),patch.object(c.time,'sleep'),patch.dict(os.environ,{'WECOM_WEBHOOK':'','EMAIL_TO':''}):
            result=c.collect_once()
            self.assertEqual(result['inserted'],1)
            self.assertIn('覆盖不完整',result['message'])
            self.assertEqual(c.collect_once()['inserted'],0)
    def test_ui(self):
        with patch.dict(os.environ,{'TENDER_ADMIN_PASSWORD':'test'}):
            import app
            db.save_settings({'EMAIL_PASS':'hidden-pass','wecom_webhook':'hidden-webhook'})
            client=app.app.test_client()
            with client.session_transaction() as session:session['logged_in']=True
            for url in ['/', '/settings','/api/stats','/api/settings','/api/items?category=campus']:
                response=client.get(url)
                self.assertEqual(response.status_code,200,url)
                self.assertNotIn(b'hidden-',response.data)
if __name__=='__main__':unittest.main()
