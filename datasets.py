import io,zipfile
import pandas as pd
import numpy as np
import requests
from storage import db,asset_for,store_frame
SOURCES={
'appliances':('UCI Appliances Energy Prediction','https://archive.ics.uci.edu/static/public/374/appliances+energy+prediction.zip','https://archive.ics.uci.edu/dataset/374/appliances-energy-prediction'),
'household':('UCI Household Electric Power Consumption','https://archive.ics.uci.edu/static/public/235/individual+household+electric+power+consumption.zip','https://archive.ics.uci.edu/dataset/235/individual+household+electric+power+consumption')}

def download(key):
    name,url,_=SOURCES[key]; data=bytearray()
    with requests.get(url,stream=True,timeout=(15,90)) as r:
        r.raise_for_status()
        for chunk in r.iter_content(262144):
            data.extend(chunk)
            if len(data)>75*1024*1024: raise ValueError('Download exceeds 75 MB limit.')
    return import_uci(key,bytes(data))

def import_uci(key,blob):
    name,url,_=SOURCES[key]
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        suffix='energydata_complete.csv' if key=='appliances' else 'household_power_consumption.txt'
        member=next((m for m in z.infolist() if m.filename.lower().endswith(suffix)),None)
        if not member or member.file_size>200*1024*1024: raise ValueError('Expected UCI dataset file missing or exceeds size limit.')
        with z.open(member) as file:
            if key=='appliances':
                f=pd.read_csv(file,usecols=['date','Appliances','lights','T_out']); f['timestamp']=pd.to_datetime(f.date); f=f.drop_duplicates('timestamp').set_index('timestamp').sort_index()
                groups=[]
                for col,label,kind in [('Appliances','Appliances (aggregate)','Aggregate'),('lights','Lighting meter','Lighting')]:
                    energy=pd.to_numeric(f[col],errors='coerce'); energy=energy.where(energy>=0); r=energy.resample('h'); out=pd.DataFrame({'energy_kwh':r.sum(min_count=6)/1000,'temperature':pd.to_numeric(f.T_out,errors='coerce').resample('h').mean(),'occupancy':np.nan}).dropna(subset=['energy_kwh']).reset_index(); groups.append((label,kind,out))
            else:
                cols=['Date','Time','Global_active_power','Sub_metering_1','Sub_metering_2','Sub_metering_3']; f=pd.read_csv(file,sep=';',usecols=cols,na_values='?',dtype={c:'float64' for c in cols[2:]}); f['timestamp']=pd.to_datetime(f.Date+' '+f.Time,format='%d/%m/%Y %H:%M:%S'); f=f.drop_duplicates('timestamp').set_index('timestamp').sort_index(); groups=[]
                # Use latest 365 days to bound CPU/DB load; original archive is larger.
                f=f[f.index>=f.index.max()-pd.Timedelta(days=365)]
                for col,label,kind,factor in [('Global_active_power','Whole household meter','Aggregate',1/60),('Sub_metering_1','Kitchen circuit','Circuit group',.001),('Sub_metering_2','Laundry circuit','Circuit group',.001),('Sub_metering_3','Water heater / AC circuit','Circuit group',.001)]:
                    s=f[col].where(f[col]>=0).resample('h').sum(min_count=60)*factor; out=s.dropna().rename('energy_kwh').to_frame(); out['temperature']=np.nan;out['occupancy']=np.nan;groups.append((label,kind,out.reset_index()))
    count=0
    with db() as c:
        before=c.total_changes
        for label,kind,out in groups:
            aid=asset_for(c,name,label,kind,name); count+=store_frame(c,aid,out)
        c.execute('INSERT INTO datasets(name,source,rows) VALUES (?,?,?)',(name,url,count))
    return count

def normalize_csv(blob):
    f=pd.read_csv(io.BytesIO(blob)); f.columns=f.columns.str.strip().str.lower()
    required={'timestamp','energy_kwh'}
    if not required.issubset(f.columns): raise ValueError('CSV needs timestamp and energy_kwh columns. Optional: temperature, occupancy.')
    initial=len(f); f['timestamp']=pd.to_datetime(f.timestamp,errors='coerce'); f['energy_kwh']=pd.to_numeric(f.energy_kwh,errors='coerce')
    if isinstance(f.timestamp.dtype,pd.DatetimeTZDtype): f['timestamp']=f.timestamp.dt.tz_convert('UTC').dt.tz_localize(None)
    for k in ['temperature','occupancy']:
        f[k]=pd.to_numeric(f[k],errors='coerce').replace([np.inf,-np.inf],np.nan) if k in f else np.nan
    f['occupancy']=f.occupancy.where(f.occupancy>=0)
    f=f.dropna(subset=['timestamp','energy_kwh']); f=f[np.isfinite(f.energy_kwh)&(f.energy_kwh>=0)]; f=f[(f.timestamp.dt.minute==0)&(f.timestamp.dt.second==0)&(f.timestamp.dt.microsecond==0)].drop_duplicates('timestamp',keep='last').sort_values('timestamp')
    if f.empty: raise ValueError('No valid hourly rows (timestamps must be on the hour, energy nonnegative).')
    return f[['timestamp','energy_kwh','temperature','occupancy']],initial-len(f)
