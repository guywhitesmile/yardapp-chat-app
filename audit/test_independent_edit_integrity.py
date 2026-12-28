
from test_structured_edit import put,vet
from test_independent_portal_matrix import new_horse,json_ok,TRAINER,rows
from test_journeys import structured
def test_repeated_edits_keep_only_current_horses_and_one_live_record():
    a,b,c=new_horse(),new_horse(),new_horse()
    m=json_ok(structured(TRAINER,'vet_board',[vet(a,'Bloods'),vet(b,'Bloods')]))
    for entries in ([vet(a,'X-ray'),vet(c,'Bloods')],[vet(a,'Bloods'),vet(b,'X-ray')],[vet(b,'Bloods'),vet(c,'X-ray')],[vet(a,'Bloods'),vet(b,'Bloods')]):
        result=json_ok(put(m['id'],'vet_board',entries))
        expected={e['horse_id']:e['values']['procedure'] for e in entries}
        assert {e['horse_id']:e['values']['procedure'] for e in result['structured']['entries']}==expected
        for h in (a,b,c):
            rr=rows('vet','audit_visiting_vet',h['id'])
            assert len(rr)==int(h['id'] in expected),(h['name'],rr)
            if rr: assert expected[h['id']] in rr[0]['title']
def test_edit_unchanged_note_updates_operational_record():
    a=new_horse()
    x=vet(a,'Bloods');x['note']='AUDIT original instruction'
    m=json_ok(structured(TRAINER,'vet_board',[x]))
    y=vet(a,'Bloods');y['note']='AUDIT changed instruction'
    json_ok(put(m['id'],'vet_board',[y]))
    r,=rows('vet','audit_visiting_vet',a['id'])
    assert 'AUDIT changed instruction' in (r.get('instructions') or ''),r
