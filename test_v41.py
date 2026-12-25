import unittest
from unittest.mock import patch
import os, tempfile
from pathlib import Path
import collector as c, sources, db, analyst, requests
class Test41(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.addCleanup(setattr,db,'DB_PATH',db.DB_PATH)
        db.DB_PATH=Path(folder.name)/'demo.db'
        with patch.dict(os.environ,{'TENDER_ADMIN_PASSWORD':'test'}):
            import app
            db.init_db()
            self.client=app.app.test_client()
            with self.client.session_transaction() as sess:sess['logged_in']=True
    def test_equal(self):
        titles=['人民政府','福利院','人民医院','消防救援大队','小学','文化馆','矿业公司']
        scores={analyst.rank('叶县'+x+'食材配送','叶县','招标公告','',{})[0] for x in titles}
        self.assertEqual(len(scores),1)
        self.assertEqual(len({analyst.sector(x,'') for x in titles}),7)
    def test_collect(self):
        rows=[dict(source='zfcg',source_name='采购网',title='平顶山市'+t,buyer='',url='https://example.org/'+str(i),external_id=str(i)) for i,t in enumerate(['机关事务管理局职工餐采购','人民医院后勤服务采购','文化馆副食品供应','小学蔬菜采购','人民医院办公电脑采购'])]
        def detail(url,*args):
            return '电脑' if url.endswith('/4') else '粮油和食材'
        with patch.object(c,'parse_zfcg_list',side_effect=[rows,[]]+[[]]*15),patch.object(c,'fetch_zfcg_detail',side_effect=detail),patch.object(sources,'portal',return_value=[]),patch.object(c,'request_html',side_effect=requests.HTTPError('403')),patch.object(c.time,'sleep'),patch.dict(os.environ,{'WECOM_WEBHOOK':'','EMAIL_TO':''}):
            r=c.collect_once()
        self.assertIn('403受限渠道',r['message'])
        self.assertEqual(r['inserted'],4)
        for unit in ['机关单位','事业单位','医疗卫生']:
            res=self.client.get('/api/items',query_string={'unit':unit}).json
            self.assertEqual(res['total'],1,unit)
        self.assertIn('全部单位',self.client.get('/').get_data(as_text=True))
if __name__=='__main__':unittest.main()
