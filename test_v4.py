import unittest, tempfile, os, io, zipfile
from pathlib import Path
from unittest.mock import patch
import db, collector as c, analyst as a

class V4(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(setattr,db,'DB_PATH',db.DB_PATH)
        db.DB_PATH=Path(tmp.name)/'demo.db'
        with patch.dict(os.environ,{'TENDER_ADMIN_PASSWORD':'demo'}):
            import app
            db.init_db()
            self.client=app.app.test_client()
            with self.client.session_transaction() as s:s['logged_in']=True
    def test_dates(self):
        t='获取文件截止：2027年1月11日 17:00；投标截止：2027年1月12日 09:00；开标时间：2027年1月12日 10:00'
        self.assertEqual(c.extract_detail_fields(t)[0],'2027-01-12 09:00')
        self.assertEqual(a.unique(a.moments(t)['open']),'2027-01-12 10:00')
        self.assertEqual(a.unique(a.moments(t)['file']),'2027-01-11 17:00')
        self.assertFalse(c.extract_detail_fields('领取文件截至2027年1月11日 17:00，响应截止另行通知')[0])
        self.assertFalse(c.extract_detail_fields(t+'。现投标截止：2027年1月14日 09:00')[0])
    def test_events(self):
        for i,s in enumerate(['招标公告','变更公告','中标结果公告','终止公告']):
            item=dict(c.PINNED_SOURCES[0],title='叶县学校食材采购'+s,external_id=str(i))
            self.assertEqual(c.upsert_item(item,'平公资采202721号')[0],'inserted')
            self.assertNotEqual(c.upsert_item(item,'平公资采202721号')[0],'inserted')
        data=self.client.get('/api/items?sort=rank').json
        self.assertEqual(data['total'],4)
        self.assertEqual(data['items'][0]['category'],'变更公告')
        self.assertEqual(data['items'][-1]['rank'],0)
    def test_desk(self):
        self.assertIn('读标工作台',self.client.get('/desk').get_data(as_text=True))
        res=self.client.post('/api/profile',json=dict(company='示例',goods='食材',areas='叶县',docs={'食品经营许可证':'2020-01-01'}))
        self.assertEqual(res.status_code,200)
        r=self.client.post('/api/review',data={'body':'食品经营许可证；营业执照；配送时间每日早上'}).json
        states={x['name']:x['state'] for x in r['cards']}
        self.assertIn('过期',states['食品经营许可证'])
        self.assertIn('未登记',states['营业执照'])
        self.assertEqual(a.rank('学校食材','叶县','招标公告','',{'areas':'叶县','goods':'食材'})[0],100)
    def test_docx(self):
        content=io.BytesIO()
        with zipfile.ZipFile(content,'w') as z:
            z.writestr('word/document.xml','<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>资格要求：食品经营许可证</w:t></w:r></w:p></w:body></w:document>')
        content.seek(0)
        r=self.client.post('/api/review',data={'file':(content,'sample.docx')})
        self.assertEqual(r.status_code,200)
        self.assertIn('段落 1',str(r.json))
        self.assertEqual(self.client.post('/api/review',data={'file':(io.BytesIO(b'xxx'),'bad.pdf')}).status_code,400)
    def test_ai_offline(self):
        with patch.dict(os.environ,{'BID_LOCAL_MODEL':'test'}),patch('requests.Session.post',side_effect=OSError):
            r=self.client.post('/api/review',data={'body':'采购公告','ai':'yes'})
            self.assertIn('模型不可用',r.json['ai'])
if __name__=='__main__':unittest.main()

