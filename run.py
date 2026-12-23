import os
import uvicorn
if __name__=='__main__':
    uvicorn.run('app:app',host=os.getenv('WATT_HOST','127.0.0.1'),port=int(os.getenv('WATT_PORT','8000')),workers=1)
