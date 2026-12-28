import sys, ast, asyncio, itertools, types, pathlib
from collections import Counter
from datetime import date,timedelta
from typing import Optional
from fastapi import HTTPException
from pydantic import BaseModel,field_validator
ROOT=pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'backend')); import structured_forms as sf
src=ast.parse((ROOT/'backend/structured.py').read_text())
sel={'TYPES','LEFT','INACTIVE','EntryIn','StructuredIn','_form_values','_race_plan','_validate','_line','_dm','scoops'}
ns=dict(globals(), FORMS=sf.FORMS, kind_of=sf.kind_of,visible=sf.visible,summary=sf.summary)
for node in src.body:
 if (isinstance(node,(ast.FunctionDef,ast.AsyncFunctionDef,ast.ClassDef)) and node.name in sel) or (isinstance(node,ast.Assign) and any(isinstance(t,ast.Name) and t.id in sel for t in node.targets)) or (isinstance(node,ast.Expr) and isinstance(node.value,ast.Call) and isinstance(node.value.func,ast.Attribute) and isinstance(node.value.func.value,ast.Name) and node.value.func.value.id=='TYPES'):
  exec(compile(ast.Module(body=[node],type_ignores=[]),'structured.py','exec'),ns)
# Local-only interface stubs. The real validation function runs, not the persistence/API layer.
async def find_all(c,q,**kw): return [{'id':x,'name':'Synthetic '+x,'status':'left' if x=='h-left' else 'active'} for x in q['id']['$in'] if x!='unknown']
async def allowed_horse_ids(m): return None
async def course_names():return {'Navan','Leopardstown'}
async def staff_named(ids):return [{'id':i,'name':'Test '+i} for i in ids]
class Decls:
 async def find_one(self,q,*a):return {'race':1,'off_time':'14:00'} if q['racecourse']=='Navan' and q['horse_id']!='nonrunner' else None
async def _guard_work(t,h,v): return None  # needs the database (open requests, results rules): covered by the API suites, not this pure check
ns.update(find_all=find_all,allowed_horse_ids=allowed_horse_ids,_guard_work=_guard_work,db=types.SimpleNamespace(hri_declarations=Decls()))
sys.modules['portals']=types.SimpleNamespace(course_names=course_names,staff_named=staff_named);sys.modules['meds']=types.SimpleNamespace(ANTIBIOTICS={'1':'Doxivet','2':'Wondercef','3':'Baytril'})
D='2026-12-23';E='2026-12-27';counts=Counter();fail=[]
async def check(t,entry,ok=True):
 try:
  res=await ns['_validate']({},ns['StructuredIn'](client_id='test-only',type=t,entries=[{'horse_id':'h1',**entry}]))
  actual=True
  if ok: ns['_line'](t,'Synthetic',res[0])
 except Exception as e:actual=False;err=str(e)
 counts[(t,ok,actual)]+=1
 if ok!=actual:fail.append((t,entry,'Accepted' if actual else err))
async def main():
 for t,form in sf.FORMS.items():
  # All discrete options (including optional omission), date variants and value boundary checks per schema.
  def combos(i,vals):
   if i==len(form['fields']):yield dict(vals);return
   f=form['fields'][i];k=f['k']
   if not sf.visible(f,vals):yield from combos(i+1,vals);return
   if f['kind']=='chips': options=f['options']+([None] if not f.get('req') else [])
   elif f['kind']=='date':options=[D,E] if f.get('req') else [None,E]
   elif f['kind']=='number':options=[f['min'],f['max'],(f['min']+f['max'])/2]
   elif f['kind']=='product':options=['Fictional product']
   else:options=[None,'Fictional note'] if not f.get('req') else ['Fictional note']
   for v in options:
    if f.get('after') and v and v<vals.get(f['after'],D):continue
    yield from combos(i+1,{**vals,**({k:v} if v is not None else {})})
  for v in combos(0,{}): await check(t,{'values':v})
  # Invalid chip value, missing mandatory date, malformed date, invalid number and missing required non-default fields.
  base=next(combos(0,{}))
  for f in form['fields']:
   if sf.visible(f,base):
    if f['kind']=='chips':await check(t,{'values':{**base,f['k']:'INVALID'}},False)
    if f['kind']=='date':await check(t,{'values':{**base,f['k']:'bad date'}},False)
    if f.get('req') and not f.get('default'):await check(t,{'values':{**base,f['k']:None}},False)
    if f['kind']=='number':await check(t,{'values':{**base,f['k']:f['max']+1}},False)
 for t in ['peptizole','antepsin','antibiotics']:
  for product in (['Doxivet','Wondercef','Baytril'] if t=='antibiotics' else [None]):
   for last in [D,E]:await check(t,{'start_date':D,'last_date':last,'product':product})
   await check(t,{'start_date':E,'last_date':D,'product':product},False)
  await check(t,{'start_date':D},False)
 for n in range(1,17):
  r=date(2027,1,18);l=r-timedelta(days=4);s=l-timedelta(days=n-1)
  for link in [False,True]: await check('peptizole',{'race_date':r.isoformat(),'days':n,'start_date':s.isoformat(),'last_date':l.isoformat(),**({'antepsin_start':(s+timedelta(days=3)).isoformat(),'antepsin_last':(r-timedelta(days=1)).isoformat()} if link else {})})
 for v in [30,37.5,45,29.9,45.1,None]:await check('temperatures',{'temperature':v},v is not None and 30<=v<=45)
 for v in ['1/2','1','2','3','0',None]:
  for temp in [None,38.2,46]:await check('leavers',{'amount_left':v,'temperature':temp},v in ns['LEFT'] and temp!=46)
 await check('oats_left',{})
 for course,horse in [('Navan','h1'),('Navan','nonrunner'),('Leopardstown','h1'),('invalid','h1')]: await check('going_racing',{'race_date':D,'racecourse':course,'horse_id':horse,'staff_ids':['s1']},course=='Navan' and horse=='h1')
 await check('vet_board',{'horse_id':'h-left','values':{'procedure':'Bloods','date':D}},False)
 print('categories',len(ns['TYPES']));print('accepted/rejected cases',sum(counts.values()),'mismatches',len(fail))
 for t in ns['TYPES']:
  print(t, sum(n for (k,o,a),n in counts.items() if k==t), 'mismatch',sum(n for (k,o,a),n in counts.items() if k==t and o!=a))
 for f in fail[:15]:print('MISMATCH',f)
 return len(fail)
raise SystemExit(1 if asyncio.run(main()) else 0)  # any mismatch fails the suite
