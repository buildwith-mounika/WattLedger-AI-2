from getpass import getpass
from storage import init,db,password
init()
p=getpass('New admin password (8+ characters): ')
if len(p)<8:raise SystemExit('Password too short.')
with db() as c:c.execute("UPDATE users SET password=?,active=1 WHERE username='admin'",(password(p),))
print('Admin password updated.')
