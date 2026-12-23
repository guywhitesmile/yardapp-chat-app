import json
from lib import call
out={}
for n in ["TEST_Iter48 Alpha","TEST_Iter48 Bravo","TEST_Iter48 Charlie"]:
    r=call("admin","POST","/horses",json={"name":n}); print(r.status_code); out[n]=r.json()["id"]
json.dump(out,open("/tmp/iter48_horses.json","w")); print(out)
