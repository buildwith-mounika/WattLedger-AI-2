"""Self-contained software smoke tests. Generated readings are test fixtures only."""
import tempfile,os,unittest,io,zipfile,re
from pathlib import Path
TEMP=tempfile.TemporaryDirectory();os.environ['WATT_DATA_DIR']=TEMP.name
os.environ['WATT_ADMIN_PASSWORD']='admin'
import pandas as pd
import numpy as np
from fastapi.testclient import TestClient
from app import app
from storage import one,rows
import datasets

def csrf(client,path):
    r=client.get(path);assert r.status_code==200,(path,r.status_code,r.text[:200]);return re.search(r'name="csrf" value="([^"]+)"',r.text).group(1)
def fixture():
    t=pd.date_range('2025-01-01',periods=600,freq='h'); energy=1.5+.4*np.sin(2*np.pi*np.arange(len(t))/24)+.08*np.cos(np.arange(len(t)))
    return pd.DataFrame({'timestamp':t,'energy_kwh':energy,'temperature':24+3*np.sin(np.arange(len(t))/24),'occupancy':(t.hour>=8).astype(int)})
class Workflow(unittest.TestCase):
    def test_complete(self):
        c=TestClient(app);self.assertEqual(c.get('/dashboard',follow_redirects=False).status_code,303)
        r=c.post('/auth/login',data={'csrf':csrf(c,'/login'),'username':'admin','password':'admin'});self.assertIn('Energy operations overview',r.text)
        def post(action,back,aid=0,**kwargs):
            r=c.post('/action/'+action,data={'csrf':csrf(c,'/'+back+('?asset='+str(aid) if aid else '')),'back':back,'asset':aid,**kwargs});self.assertEqual(r.status_code,200);self.assertNotIn('flash error',r.text,r.text[:300]);return r
        post('create_asset','equipment',building='Test building',name='Test asset',kind='HVAC');aid=one("SELECT id FROM assets WHERE name='Test asset'")['id']
        t=fixture(); r=c.post('/action/upload',data={'csrf':csrf(c,'/equipment?asset='+str(aid)),'back':'equipment','asset':aid},files={'file':('test.csv',t.to_csv(index=False),'text/csv')});self.assertNotIn('flash error',r.text);self.assertEqual(one('SELECT count(*) n FROM readings')['n'],600)
        r=post('train','training',aid);self.assertIn('Model comparison',r.text);self.assertIn('XGBoost',r.text)
        for h in [1,24,168]:
            r=post('forecast','forecast',aid,horizon=h);self.assertIn(f'{h}-hour forecast',r.text)
        r=post('reading','monitor',aid,timestamp='2025-01-26T00:00',energy='20');self.assertIn('High',r.text)
        e=one("SELECT * FROM events WHERE severity='High'");self.assertIsNotNone(e);self.assertEqual(one('SELECT count(*) n FROM notifications')['n'],1)
        r=post('investigate','investigations',event=e['id'],status='Closed',notes='Fixture inspected');self.assertEqual(one('SELECT status FROM events WHERE id=?',(e['id'],))['status'],'Closed')
        post('read_alerts','alerts');self.assertEqual(one('SELECT count(*) n FROM notification_reads')['n'],1)
        r=c.post('/api/replay/'+str(aid),headers={'X-CSRF-Token':csrf(c,'/monitor?asset='+str(aid))});self.assertEqual(r.status_code,200,r.text)
        for v in ['dashboard','equipment','datasets','training','forecast','monitor','investigations','alerts','reports','users','settings','profile']:
            self.assertEqual(c.get('/'+v).status_code,200,v)
        self.assertTrue(c.get('/export/pdf').content.startswith(b'%PDF'));self.assertIn('severity',c.get('/export/investigations').text)
        self.assertEqual(c.post('/action/train',data={'asset':aid}).status_code,403)
        op=TestClient(app);op.post('/auth/register',data={'csrf':csrf(op,'/register'),'name':'Operator Test','username':'operator1','password':'Testpass123'});op.post('/auth/login',data={'csrf':csrf(op,'/login'),'username':'operator1','password':'Testpass123'});self.assertEqual(op.get('/training').status_code,403);self.assertEqual(op.get('/monitor').status_code,200);self.assertEqual(op.post('/action/train',data={'csrf':csrf(op,'/monitor'),'asset':aid}).status_code,403)
    def test_missing_environment_features(self):
        import engine
        f=fixture().drop(columns=['temperature','occupancy'])
        bundle=engine.train(f)
        self.assertEqual(len(engine.forecast(bundle,f,24)),24)
        out=engine.inspect(f,'2025-01-26 00:00:00',20.0)
        self.assertEqual(out['severity'],'High')
        self.assertIsNotNone(out['bollinger_upper'])
    def test_uci_parser(self):
        t=pd.date_range('2025-02-01',periods=12,freq='10min');f=pd.DataFrame({'date':t,'Appliances':100,'lights':10,'T_out':20});b=io.BytesIO()
        with zipfile.ZipFile(b,'w') as z:z.writestr('energydata_complete.csv',f.to_csv(index=False))
        n=datasets.import_uci('appliances',b.getvalue());self.assertEqual(n,4);r=one("SELECT r.energy_kwh FROM readings r JOIN assets a ON a.id=r.asset_id WHERE a.name='Appliances (aggregate)'");self.assertAlmostEqual(r['energy_kwh'],.6)
        t=pd.date_range('2025-02-01',periods=120,freq='min');f=pd.DataFrame({'Date':t.strftime('%d/%m/%Y'),'Time':t.strftime('%H:%M:%S'),'Global_active_power':1.2,'Sub_metering_1':1,'Sub_metering_2':2,'Sub_metering_3':3});b=io.BytesIO()
        with zipfile.ZipFile(b,'w') as z:z.writestr('household_power_consumption.txt',f.to_csv(index=False,sep=';'))
        self.assertEqual(datasets.import_uci('household',b.getvalue()),8)
        r=one("SELECT r.energy_kwh FROM readings r JOIN assets a ON a.id=r.asset_id WHERE a.name='Whole household meter'");self.assertAlmostEqual(r['energy_kwh'],1.2)
if __name__=='__main__':unittest.main()
