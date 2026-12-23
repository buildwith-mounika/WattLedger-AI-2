import os,secrets,json,io,csv,math,threading
from pathlib import Path
from datetime import datetime
import joblib
import pandas as pd
from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware
from jinja2 import Environment,FileSystemLoader,select_autoescape
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.platypus import SimpleDocTemplate,Paragraph,Spacer,Table,TableStyle
from reportlab.lib.styles import getSampleStyleSheet
from xml.sax.saxutils import escape
from storage import ROOT,DATA,MODEL,db,init,rows,one,audit,password,verify,asset_frame,asset_for,store_frame
import engine,datasets

init(); app=FastAPI(title='WattLedger AI'); app.mount('/static',StaticFiles(directory=ROOT/'static'),name='static')
secretfile=DATA/'session.key'
if not secretfile.exists(): secretfile.write_text(secrets.token_hex(32))
app.add_middleware(SessionMiddleware,secret_key=secretfile.read_text().strip(),same_site='lax',https_only=os.getenv('WATT_HTTPS')=='1')
env=Environment(loader=FileSystemLoader(ROOT/'templates'),autoescape=select_autoescape(['html'])); LOCK=threading.Lock()

def user(request):
    uid=request.session.get('uid'); return one('SELECT id,username,name,role,active FROM users WHERE id=? AND active=1',(uid,)) if uid else None

def redirect(path='/dashboard'): return RedirectResponse(path,status_code=303)
def flash(request,msg,kind='ok'): request.session['flash']=[str(msg)[:400],kind]
def token(request):
    if 'csrf' not in request.session: request.session['csrf']=secrets.token_urlsafe(32)
    return request.session['csrf']
def page(request,template,**ctx):
    u=user(request); unread=one('SELECT count(*) n FROM notifications n WHERE NOT EXISTS(SELECT 1 FROM notification_reads r WHERE r.notification_id=n.id AND r.user_id=?)',(u['id'],))['n'] if u else 0
    return HTMLResponse(env.get_template(template).render(request=request,u=u,csrf=token(request),flash=request.session.pop('flash',None),unread=unread,**ctx))
def assets(): return rows('SELECT a.*,b.name building,(SELECT count(*) FROM readings r WHERE r.asset_id=a.id) count,(SELECT best FROM models m WHERE m.asset_id=a.id) best FROM assets a JOIN buildings b ON b.id=a.building_id ORDER BY b.name,a.name')
def selected(aid):
    a=one('SELECT a.*,b.name building FROM assets a JOIN buildings b ON b.id=a.building_id WHERE a.id=?',(int(aid),))
    if not a: raise ValueError('Select a valid equipment / meter.')
    return a

def number(v,name,minimum=None):
    x=float(v)
    if not math.isfinite(x) or (minimum is not None and x<minimum): raise ValueError(f'Invalid {name}.')
    return x

def assess(aid,t,actual,mode):
    asset_name=selected(aid)['name']; s={r['key']:float(r['value']) for r in rows('SELECT * FROM settings')}; out=engine.inspect(asset_frame(aid),t,actual,**s)
    with db() as c:
        c.execute('INSERT OR IGNORE INTO events(asset_id,timestamp,actual,expected,severity,details,mode,status) VALUES (?,?,?,?,?,?,?,?)',(aid,str(pd.Timestamp(t)),actual,out['expected'],out['severity'],json.dumps(out),mode,'Closed' if out['severity']=='Normal' else 'Open'))
        e=c.execute('SELECT id,severity FROM events WHERE asset_id=? AND timestamp=?',(aid,str(pd.Timestamp(t)))).fetchone()
        if e['severity']!='Normal': c.execute('INSERT OR IGNORE INTO notifications(event_id,message) VALUES (?,?)',(e['id'],f"{e['severity']} anomaly: {asset_name} at {t}"))
    return out

@app.get('/')
def home(request:Request): return redirect('/dashboard' if user(request) else '/login')
@app.get('/login')
def login_page(request:Request): return page(request,'auth.html',register=False)
@app.get('/register')
def register_page(request:Request): return page(request,'auth.html',register=True)
@app.post('/auth/{action}')
async def auth(request:Request,action:str):
    f=await request.form()
    if not secrets.compare_digest(str(f.get('csrf','')),token(request)): raise HTTPException(403,'Invalid CSRF token')
    try:
        if action=='logout': request.session.clear();return redirect('/login')
        name=str(f.get('username','')).strip().lower(); p=str(f.get('password',''))
        if action=='register':
            display=str(f.get('name','')).strip()
            if not name or not display or len(p)<8 or len(name)>64: raise ValueError('Enter name, username (max 64) and password (8+ characters).')
            if one('SELECT id FROM users WHERE username=?',(name,)): raise ValueError('Username already exists.')
            with db() as c:c.execute('INSERT INTO users(username,name,password,role) VALUES (?,?,?,?)',(name,display,password(p),'operator'))
            flash(request,'Operator account created. Please sign in.');return redirect('/login')
        if action!='login':raise ValueError('Unknown action.')
        u=one('SELECT * FROM users WHERE username=? AND active=1',(name,))
        if not u or not verify(p,u['password']):raise ValueError('Invalid username or password.')
        request.session.clear();request.session['uid']=u['id'];audit(u['id'],'Signed in');return redirect()
    except Exception as ex:flash(request,ex,'error');return redirect('/register' if action=='register' else '/login')

@app.get('/{view}')
def view(request:Request,view:str,asset:int=0):
    u=user(request)
    if not u:return redirect('/login')
    allowed={'dashboard','datasets','equipment','training','forecast','monitor','investigations','alerts','reports','users','settings','profile'}
    if view not in allowed:raise HTTPException(404)
    if view in {'datasets','training','users','settings'} and u['role']!='admin':raise HTTPException(403)
    aa=assets(); aid=asset or (aa[0]['id'] if aa else 0); a=next((a for a in aa if a['id']==aid),None)
    if not a:aid=0
    recent=rows('SELECT r.timestamp time,r.energy_kwh actual FROM readings r WHERE asset_id=? ORDER BY timestamp DESC LIMIT 168',(aid,))[::-1]
    ev=rows('SELECT e.*,a.name asset FROM events e JOIN assets a ON a.id=e.asset_id ORDER BY e.id DESC LIMIT 200');
    for e in ev:e['detail']=json.loads(e['details'])
    anomalies=rows("SELECT e.*,a.name asset FROM events e JOIN assets a ON a.id=e.asset_id WHERE e.severity!='Normal' ORDER BY (e.status='Closed'),e.id DESC LIMIT 200");
    for e in anomalies:e['detail']=json.loads(e['details'])
    daily=rows("SELECT substr(timestamp,1,10) time,round(sum(energy_kwh),4) actual,count(*) n FROM readings WHERE asset_id=? GROUP BY substr(timestamp,1,10) ORDER BY time DESC LIMIT 7",(aid,))[::-1]
    severity_counts={r['severity']:r['n'] for r in rows("SELECT severity,count(*) n FROM events WHERE severity!='Normal' AND status!='Closed' GROUP BY severity")}
    peak=one("SELECT substr(timestamp,12,2) hour,avg(energy_kwh) avg FROM readings WHERE asset_id=? GROUP BY substr(timestamp,12,2) ORDER BY avg DESC LIMIT 1",(aid,))
    unoccupied=one("SELECT count(*) n,avg(energy_kwh) avg FROM readings WHERE asset_id=? AND occupancy=0",(aid,))
    latest=one('SELECT * FROM forecasts WHERE asset_id=? ORDER BY id DESC LIMIT 1',(aid,)); m=one('SELECT * FROM models WHERE asset_id=?',(aid,));
    if m:m['metrics']=json.loads(m['metrics'])
    if latest:latest['points']=json.loads(latest['points'])
    # display real stored counts, not limited recent events
    counts={k:one(sql)['n'] for k,sql in {'buildings':'SELECT count(*) n FROM buildings','assets':'SELECT count(*) n FROM assets','readings':'SELECT count(*) n FROM readings','faults':"SELECT count(*) n FROM events WHERE severity!='Normal' AND status!='Closed'",'models':'SELECT count(*) n FROM models'}.items()}
    return page(request,'main.html',view=view,aa=aa,a=a,aid=aid,recent=recent,events=ev,anomalies=anomalies,latest=latest,m=m,counts=counts,daily=daily,severity_counts=severity_counts,peak=peak,unoccupied=unoccupied,sources=datasets.SOURCES,ds=rows('SELECT * FROM datasets ORDER BY id DESC'),operators=rows('SELECT id,username,name,role,active FROM users ORDER BY id'),settings={r['key']:r['value'] for r in rows('SELECT * FROM settings')},alerts=rows('SELECT n.*,e.severity,e.status,EXISTS(SELECT 1 FROM notification_reads r WHERE r.notification_id=n.id AND r.user_id=?) seen FROM notifications n JOIN events e ON e.id=n.event_id ORDER BY n.id DESC LIMIT 200',(u['id'],)),history=rows('SELECT f.id,f.horizon,f.total,f.created,a.name asset FROM forecasts f JOIN assets a ON a.id=f.asset_id ORDER BY f.id DESC LIMIT 100'),auditlog=rows('SELECT a.created,a.action,u.username FROM audit a LEFT JOIN users u ON u.id=a.user_id ORDER BY a.id DESC LIMIT 100'))

@app.post('/action/{action}')
async def action(request:Request,action:str):
    u=user(request)
    if not u:raise HTTPException(401)
    f=await request.form(); back=str(f.get('back','dashboard')); aid=str(f.get('asset','0'))
    if back not in {'dashboard','datasets','equipment','training','forecast','monitor','investigations','alerts','reports','users','settings','profile'}:back='dashboard'
    if not secrets.compare_digest(str(f.get('csrf','')),token(request)):raise HTTPException(403,'Invalid CSRF token')
    if action in {'download','import_uci','train','toggle','thresholds','create_asset'} and u['role']!='admin':raise HTTPException(403)
    # Heavy actions run off event loop; lock serializes mutations in this single-worker deployment.
    from starlette.concurrency import run_in_threadpool
    try:
        payload=None
        if action in {'upload','import_uci'}:
            file=f.get('file')
            if not file or not hasattr(file,'read'):raise ValueError('Choose a file.')
            try: payload=await file.read(75*1024*1024+1)
            finally: await file.close()
            if len(payload)>75*1024*1024:raise ValueError('File exceeds 75 MB.')
        msg,newaid=await run_in_threadpool(perform,action,f,u,payload)
        aid=str(newaid or aid);audit(u['id'],action+': '+msg);flash(request,msg)
    except Exception as ex:flash(request,ex,'error')
    return redirect('/'+back+('?asset='+aid if aid.isdigit() and aid!='0' else ''))

def perform(action,f,u,payload):
    with LOCK:
        aid=int(f.get('asset',0)); msg='Saved.'
        if action in {'download','import_uci'}:
            key=str(f.get('source')); n=datasets.download(key) if action=='download' else datasets.import_uci(key,payload);msg=f'Imported {n:,} normalized hourly records (duplicate timestamps ignored).'
        elif action=='create_asset':
            b=str(f.get('building','')).strip(); name=str(f.get('name','')).strip();kind=str(f.get('kind','')).strip()
            if not b or not name or not kind:raise ValueError('Enter building, equipment name and type.')
            with db() as c:aid=asset_for(c,b,name,kind,'Custom equipment')
            msg='Equipment registered.'
        elif action=='upload':
            a=selected(aid); fr,dropped=datasets.normalize_csv(payload)
            if a['source']!='Custom equipment':raise ValueError('Custom CSV upload requires a registered custom equipment, not a UCI meter.')
            with db() as c:
                n=store_frame(c,aid,fr);c.execute('INSERT INTO datasets(name,source,rows) VALUES (?,?,?)',(a['name'],'Operator CSV',n))
            msg=f'Imported {n} valid rows; {dropped} invalid/duplicate rows removed. Existing timestamps ignored. Use replay or assess latest to detect faults.'
        elif action=='train':
            selected(aid); bundle=engine.train(asset_frame(aid)); path=MODEL/f'{aid}.joblib'; tmp=path.with_suffix('.tmp');joblib.dump(bundle,tmp);tmp.replace(path)
            meta={k:v for k,v in bundle.items() if k!='model'}
            with db() as c:c.execute('INSERT INTO models(asset_id,best,metrics) VALUES (?,?,?) ON CONFLICT(asset_id) DO UPDATE SET best=excluded.best,metrics=excluded.metrics,trained=CURRENT_TIMESTAMP',(aid,bundle['best'],json.dumps(meta)))
            msg='Training finished. Selected by validation MAE: '+bundle['best']
        elif action=='forecast':
            selected(aid); horizon=int(f.get('horizon')); 
            if horizon not in (1,24,168):raise ValueError('Invalid forecast horizon.')
            path=MODEL/f'{aid}.joblib'
            if not path.exists():raise ValueError('Ask Admin to train models for this equipment first.')
            result=engine.forecast(joblib.load(path),asset_frame(aid),horizon);total=sum(x['predicted'] for x in result)
            with db() as c:c.execute('INSERT INTO forecasts(asset_id,user_id,horizon,total,points) VALUES (?,?,?,?,?)',(aid,u['id'],horizon,total,json.dumps(result)))
            msg=f'{horizon}-hour forecast generated: {total:.3f} kWh.'
        elif action in {'assess','reading','replay'}:
            a=selected(aid)
            if action=='reading':
                if a['source']!='Custom equipment':raise ValueError('Live readings require custom equipment.')
                t=pd.Timestamp(f.get('timestamp')); actual=number(f.get('energy'),'energy',0)
                if pd.isna(t) or t.tz is not None or t!=t.floor('h'):raise ValueError('Use local hourly timestamp without timezone or minutes.')
                temp=number(f.get('temperature'),'temperature') if f.get('temperature') else None;occ=number(f.get('occupancy'),'occupancy',0) if f.get('occupancy') else None
                with db() as c:
                    if c.execute('SELECT 1 FROM readings WHERE asset_id=? AND timestamp=?',(aid,str(t))).fetchone():raise ValueError('Timestamp already exists.')
                    c.execute('INSERT INTO readings VALUES (?,?,?,?,?)',(aid,str(t),actual,temp,occ))
                mode='Manual live entry'
            elif action=='replay':
                r=one('SELECT r.timestamp,r.energy_kwh FROM readings r WHERE r.asset_id=? AND r.timestamp>(SELECT timestamp FROM readings WHERE asset_id=? ORDER BY timestamp LIMIT 1 OFFSET 47) AND NOT EXISTS(SELECT 1 FROM events e WHERE e.asset_id=r.asset_id AND e.timestamp=r.timestamp) ORDER BY r.timestamp LIMIT 1',(aid,aid))
                if not r:raise ValueError('No unassessed replay readings with enough history.')
                t=r['timestamp'];actual=r['energy_kwh'];mode='Historical replay'
            else:
                r=one('SELECT timestamp,energy_kwh FROM readings WHERE asset_id=? ORDER BY timestamp DESC LIMIT 1',(aid,))
                if not r:raise ValueError('No readings available.')
                t=r['timestamp'];actual=r['energy_kwh'];mode='Historical assessment'
            try:out=assess(aid,t,actual,mode);msg=f"{out['severity']} | actual {out['actual']} kWh | expected {out['expected']} kWh."
            except ValueError as e:
                if action!='reading':raise
                msg='Reading saved; '+str(e)
        elif action=='investigate':
            eid=int(f.get('event'));status=str(f.get('status'));notes=str(f.get('notes','')).strip()
            if status not in {'Open','Investigating','Closed'}:raise ValueError('Invalid status.')
            if status=='Closed' and not notes:raise ValueError('Enter inspection or maintenance notes before closing.')
            with db() as c:c.execute("UPDATE events SET status=?,notes=? WHERE id=? AND severity!='Normal'",(status,notes,eid))
            msg='Investigation updated.'
        elif action=='read_alerts':
            with db() as c:c.execute('INSERT OR IGNORE INTO notification_reads SELECT id,? FROM notifications',(u['id'],))
            msg='Notifications marked as read.'
        elif action=='toggle':
            with db() as c:c.execute("UPDATE users SET active=1-active WHERE id=? AND role='operator'",(int(f.get('uid')),))
            msg='Operator status updated.'
        elif action=='thresholds':
            vals=[number(f.get(k),k,.1) for k in ['low','medium','high']]
            if not vals[0]<vals[1]<vals[2]:raise ValueError('Thresholds must be increasing.')
            with db() as c:c.executemany('UPDATE settings SET value=? WHERE key=?',[(str(v),k) for k,v in zip(['low','medium','high'],vals)])
            msg='Thresholds updated for future assessments.'
        elif action=='password':
            current=one('SELECT password FROM users WHERE id=?',(u['id'],)); new=str(f.get('new',''))
            if not verify(str(f.get('old','')),current['password']) or len(new)<8:raise ValueError('Current password incorrect or new password shorter than 8 characters.')
            with db() as c:c.execute('UPDATE users SET password=? WHERE id=?',(password(new),u['id']))
            msg='Password changed.'
        else:raise ValueError('Unknown operation.')
        return msg,aid

@app.post('/api/replay/{aid}')
async def replay(request:Request,aid:int):
    u=user(request)
    if not u:raise HTTPException(401)
    if not secrets.compare_digest(request.headers.get('X-CSRF-Token',''),token(request)):raise HTTPException(403)
    from starlette.concurrency import run_in_threadpool
    try:
        msg,_=await run_in_threadpool(perform,'replay',{'asset':aid},u,None);return {'message':msg}
    except Exception as e:return JSONResponse({'message':str(e)},400)

@app.get('/export/{kind}')
def export(request:Request,kind:str,asset:int=0):
    if not user(request):raise HTTPException(401)
    if kind not in {'template','readings','forecast','investigations','pdf'}:raise HTTPException(404)
    if kind=='template':return Response('timestamp,energy_kwh,temperature,occupancy\n',media_type='text/csv',headers={'Content-Disposition':'attachment; filename=equipment_template.csv'})
    if kind=='readings':data=rows('SELECT timestamp,energy_kwh,temperature,occupancy FROM readings WHERE asset_id=? ORDER BY timestamp',(asset,));fields=['timestamp','energy_kwh','temperature','occupancy']
    elif kind=='forecast':
        rec=one('SELECT points FROM forecasts WHERE asset_id=? ORDER BY id DESC LIMIT 1',(asset,));data=json.loads(rec['points']) if rec else [];fields=['time','predicted']
    else:
        data=rows("SELECT a.name equipment,e.timestamp,e.actual,e.expected,e.severity,e.mode,e.status,e.notes FROM events e JOIN assets a ON a.id=e.asset_id WHERE e.severity!='Normal' ORDER BY e.id DESC");fields=['equipment','timestamp','actual','expected','severity','mode','status','notes']
    if kind=='pdf':
        buf=io.BytesIO();styles=getSampleStyleSheet();story=[Paragraph('WattLedger AI | Investigation Report',styles['Title']),Paragraph('Generated '+datetime.now().isoformat(timespec='seconds'),styles['Normal']),Spacer(1,12)]
        for r in data:
            story.extend([Paragraph(escape(f"{r['equipment']} | {r['severity']} | {r['timestamp']}"),styles['Heading3']),Paragraph(escape(f"Actual: {r['actual']} kWh | Expected: {r['expected']} kWh | {r['mode']} | {r['status']}"),styles['Normal']),Paragraph(escape(r['notes'] or 'No inspection notes.'),styles['Normal']),Spacer(1,8)])
        if not data:story.append(Paragraph('No recorded anomalies.',styles['Normal']))
        SimpleDocTemplate(buf,pagesize=A4).build(story);return Response(buf.getvalue(),media_type='application/pdf',headers={'Content-Disposition':'attachment; filename=investigations.pdf'})
    out=io.StringIO();w=csv.DictWriter(out,fieldnames=fields);w.writeheader()
    for r in data:w.writerow({k:("'"+v if isinstance(v,str) and v.startswith(('=','+','-','@')) else v) for k,v in r.items()})
    return Response(out.getvalue(),media_type='text/csv',headers={'Content-Disposition':f'attachment; filename={kind}.csv'})
