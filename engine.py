"""CPU forecasting and causal equipment anomaly detection."""
import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestRegressor, IsolationForest
from sklearn.linear_model import LinearRegression
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from sklearn.impute import SimpleImputer
from sklearn.pipeline import make_pipeline
from xgboost import XGBRegressor

FEATURES=['hour_sin','hour_cos','weekday_sin','weekday_cos','lag1','lag2','lag24','lag48','lag168','mean24','temp_prev','occupancy_prev']

def hourly(frame):
    f=frame.copy(); f['timestamp']=pd.to_datetime(f['timestamp'],errors='raise'); f=f.sort_values('timestamp').drop_duplicates('timestamp',keep='last').set_index('timestamp')
    if len(f) and f.index[-1]-f.index[0]>pd.Timedelta(days=3660): raise ValueError('Hourly history spans more than 10 years. Split the dataset.')
    for col in ['temperature','occupancy']:
        if col not in f: f[col]=np.nan
    # All normalized rows represent one hourly energy interval.
    return f[['energy_kwh','temperature','occupancy']].asfreq('h')

def features(f):
    t=f.index; y=f.energy_kwh
    x=pd.DataFrame(index=t)
    x['hour_sin']=np.sin(2*np.pi*t.hour/24); x['hour_cos']=np.cos(2*np.pi*t.hour/24)
    x['weekday_sin']=np.sin(2*np.pi*t.dayofweek/7); x['weekday_cos']=np.cos(2*np.pi*t.dayofweek/7)
    for lag in [1,2,24,48,168]: x[f'lag{lag}']=y.shift(lag)
    x['mean24']=y.shift(1).rolling(24,min_periods=18).mean()
    x['temp_prev']=f.temperature.shift(1); x['occupancy_prev']=f.occupancy.shift(1)
    return x[FEATURES]

def models():
    return {'XGBoost':XGBRegressor(n_estimators=100,max_depth=4,learning_rate=.06,subsample=.9,n_jobs=2,random_state=42,objective='reg:squarederror'), 'Random Forest':RandomForestRegressor(n_estimators=80,max_depth=14,min_samples_leaf=2,n_jobs=2,random_state=42), 'Linear Regression':LinearRegression()}


def train(frame):
    f = hourly(frame)
    x = features(f)
    y = f.energy_kwh

    # Convert all feature columns to numeric values
    x = x.apply(pd.to_numeric, errors='coerce')
    y = pd.to_numeric(y, errors='coerce')

    # Replace infinite values
    x = x.replace([np.inf, -np.inf], np.nan)
    y = y.replace([np.inf, -np.inf], np.nan)

    # Fill missing optional feature values
    x = x.fillna(0)

    # Keep rows with valid energy targets and required lag features
    valid = (
        y.notna()
        & features(f)[['lag1', 'lag24', 'lag168', 'mean24']]
            .notna().all(axis=1)
    )

    x = x.loc[valid]
    y = y.loc[valid]

    # Final data validation
    if x.isnull().values.any():
        raise ValueError("Missing values still exist in input features.")

    if not np.isfinite(x.to_numpy(dtype=float)).all():
        raise ValueError("Input features contain infinite values.")

    if len(y) < 240:
        raise ValueError(
            'Need at least 240 usable hourly samples after '
            '168-hour lag warmup.'
        )

    print("Dataset shape:", x.shape)
    print("Remaining NaN values:", x.isnull().sum().sum())
    print("Missing target values:", y.isnull().sum())

    # Chronological train, validation and test split
    split = int(len(y) * 0.8)
    val = int(split * 0.8)

    scores = []
    fitted = {}
    series = {}

    for name, est in models().items():

        # Keep imputation inside the ML pipeline
        m = make_pipeline(
            SimpleImputer(strategy='constant', fill_value=0),
            est
        )

        # Validation training
        m.fit(x.iloc[:val], y.iloc[:val])

        validation_pred = np.maximum(
            0, m.predict(x.iloc[val:split])
        )

        validation_mae = float(
            mean_absolute_error(
                y.iloc[val:split],
                validation_pred
            )
        )

        # Train using development data
        m.fit(x.iloc[:split], y.iloc[:split])

        test_pred = np.maximum(
            0, m.predict(x.iloc[split:])
        )

        truth = y.iloc[split:]

        scores.append({
            'model': name,
            'validation_mae': validation_mae,
            'mae': float(mean_absolute_error(truth, test_pred)),
            'rmse': float(np.sqrt(
                mean_squared_error(truth, test_pred)
            )),
            'r2': float(r2_score(truth, test_pred))
        })

        fitted[name] = m

        series[name] = [
            {
                'time': str(t),
                'actual': round(float(a), 4),
                'predicted': round(float(b), 4)
            }
            for t, a, b in zip(
                truth.index[-168:],
                truth.iloc[-168:],
                test_pred[-168:]
            )
        ]

    # Select the best model using validation MAE
    best = min(
        scores,
        key=lambda s: s['validation_mae']
    )['model']

    # Retrain selected model using complete valid history
    fitted[best].fit(x, y)

    print("Best model:", best)
    print("Model training completed successfully!")

    return {
        'model': fitted[best],
        'best': best,
        'scores': scores,
        'comparison': series[best],
        'train_count': split,
        'test_count': len(y) - split,
        'last_timestamp': str(f.index[-1])
    }


def forecast(bundle,frame,horizon):
    f=hourly(frame).tail(200).copy()
    if len(f)<169 or f.energy_kwh.iloc[-1:].isna().any(): raise ValueError('Forecast needs recent hourly history.')
    result=[]; temp=f.temperature.dropna(); occ=f.occupancy.dropna(); temp=temp.iloc[-1] if len(temp) else np.nan; occ=occ.iloc[-1] if len(occ) else np.nan
    for _ in range(horizon):
        t=f.index[-1]+pd.Timedelta(hours=1); f.loc[t]=[np.nan,temp,occ]
        row=features(f).iloc[[-1]]
        if row[['lag1','lag24','lag168','mean24']].isna().any(axis=None): raise ValueError('Recent history has gaps in required lag intervals; upload continuous hourly readings.')
        value=max(0,float(bundle['model'].predict(row)[0])); f.loc[t,'energy_kwh']=value
        result.append({'time':str(t),'predicted':round(value,4)})
        f=f.tail(200)
    return result

def inspect(frame,timestamp,actual,low=2,medium=3,high=5):
    """Past-only baseline: matching hour of day, robust scale, plus Isolation Forest."""
    t=pd.Timestamp(timestamp); h=hourly(frame); h=h[h.index<t].tail(24*60); h=h.dropna(subset=['energy_kwh'])
    if len(h)<48: raise ValueError('At least 48 earlier hourly readings required for anomaly assessment.')
    same=h[h.index.hour==t.hour].energy_kwh
    base=same if len(same)>=5 else h.energy_kwh.tail(168)
    expected=float(base.median()); mad=float(np.median(np.abs(base-expected))); scale=max(1.4826*mad,.05*max(expected,.01),.005)
    z=(actual-expected)/scale; a=abs(z)
    # Existing WattLedger residual-Bollinger method: compare each historical
    # observation with a causal same-hour expanding median, then estimate
    # residual mean and standard deviation from recent completed observations.
    pred=h.groupby(h.index.hour).energy_kwh.transform(lambda v:v.shift(1).expanding(min_periods=3).median())
    residuals=(h.energy_kwh-pred).dropna().tail(168)
    if len(residuals)>=24:
        residual_mean=float(residuals.mean()); residual_std=max(float(residuals.std(ddof=0)),.005)
        b_low=max(0,expected+residual_mean-2*residual_std); b_high=max(b_low,expected+residual_mean+2*residual_std)
        band_flag=actual<b_low or actual>b_high
    else:
        b_low=b_high=None; band_flag=None
    # Fit on prior observations only; secondary evidence, not severity ground truth.
    arr=np.asarray(base).reshape(-1,1); iso=IsolationForest(n_estimators=40,contamination='auto',random_state=42,n_jobs=1).fit(arr)
    isolated=bool(iso.predict([[actual]])[0]==-1)
    severity='High' if a>=high else 'Medium' if a>=medium else 'Low' if a>=low else 'Normal'
    direction='Excess consumption' if z>0 else 'Unexpected low consumption'
    if severity=='Normal': direction='Within expected range'
    return {'expected':round(expected,4),'actual':round(actual,4),'lower':round(max(0,expected-low*scale),4),'upper':round(expected+low*scale,4),'z':round(z,2),'severity':severity,'type':direction,'isolation_flag':isolated,'bollinger_lower':round(b_low,4) if b_low is not None else None,'bollinger_upper':round(b_high,4) if b_high is not None else None,'bollinger_flag':band_flag,'history_count':len(h),'explanation':f'Actual {actual:.3f} kWh vs historical median {expected:.3f} kWh; robust deviation {z:.2f}. Isolation Forest flag: {isolated}. Residual Bollinger flag: {band_flag} (None = insufficient baseline).', 'recommendation':('Check operating schedule, load, controls and meter accuracy; inspect equipment if deviation persists.' if z>0 else 'Check planned shutdown, power supply, meter connectivity and equipment operating state.') if severity!='Normal' else 'Continue monitoring; compare energy use during occupied and unoccupied periods when occupancy data are available.'}
