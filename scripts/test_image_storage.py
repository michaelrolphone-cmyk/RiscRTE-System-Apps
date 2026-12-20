#!/usr/bin/env python3
import json,unittest
from compose_shared_app_cohort import digest
from image_storage import ordinary_images,apply,fit
class Storage(unittest.TestCase):
 def fixture(self):
  data={'default.elf':b'\x7fELF'+b'a'*4092,'driver.elf':b'\x7fELF'+b'b'*4092,'mirror.elf':b'\x7fELF'+b'c'*4092,'data.bin':b'preserved'}
  for path,typ,filename in [('default.json','application','default.elf'),('driver.json','driver','driver.elf'),('mirror.json','application','mirror.elf')]:
   data[path]=json.dumps({'type':typ,'file_name':filename}).encode()
  data['boot.json']=json.dumps({'drivers':[{'manifest':'driver.json'}],'app_capabilities':[{'manifest':'default.json','grants':[]},{'manifest':'mirror.json','image_source':{'path':'Apps/mirror.elf','internal_fallback':True}}]}).encode()
  return data
 def test_exact_recovery_and_unrelated_bytes(self):
  data=self.fixture();self.assertEqual(ordinary_images(data),{'default.elf'})
  out,r=apply(data,['default.elf'],{'default.elf':digest(data['default.elf'])})
  self.assertTrue(r['canonical_recovery_verified']);self.assertLess(len(out['default.elf']),len(data['default.elf']))
  for name in data:
   if name!='default.elf':self.assertEqual(out[name],data[name])
 def test_forbidden_roles_and_stale_baselines(self):
  data=self.fixture()
  for names,pins in [(['driver.elf'],{'driver.elf':digest(data['driver.elf'])}),(['mirror.elf'],{'mirror.elf':digest(data['mirror.elf'])}),(['data.bin'],{'data.bin':digest(data['data.bin'])}),(['default.elf'],{'default.elf':'stale'}),(['default.elf','default.elf'],{'default.elf':digest(data['default.elf'])}),([] ,{'default.elf':'unused'})]:
   with self.assertRaises(ValueError):apply(data,names,pins)
 def test_driver_app_alias_is_not_eligible(self):
  data=self.fixture();boot=json.loads(data['boot.json']);boot['drivers'].append({'manifest':'default.json'});data['boot.json']=json.dumps(boot).encode()
  self.assertEqual(ordinary_images(data),set())
 def test_mirror_and_catalog_aliases_refuse_all_rows(self):
  for field,value in [('image_source',{'path':'Apps/default.elf'}),('catalog_authority',True)]:
   data=self.fixture();boot=json.loads(data['boot.json']);boot['app_capabilities'].append({'manifest':'default.json',field:value});data['boot.json']=json.dumps(boot).encode()
   self.assertEqual(ordinary_images(data),set())
 def test_fit_uses_original_capacity_and_preserves_raw_when_possible(self):
  data=self.fixture()
  class SpiffsFullError(Exception):pass
  def pack(entries,size):
   if sum(map(len,entries.values()))>size:raise SpiffsFullError()
   return b'image',{}
  raw,record=fit(data,100000,pack);self.assertEqual(raw,data);self.assertIsNone(record)
  size=sum(map(len,data.values()))-2000
  stored,record=fit(data,size,pack)
  self.assertEqual(record['selected'],['default.elf']);self.assertLess(sum(map(len,stored.values())),size)
  with self.assertRaises(ValueError):fit(data,1,pack)
  def broken(entries,size):raise RuntimeError('not capacity')
  with self.assertRaisesRegex(RuntimeError,'not capacity'):fit(data,1,broken)
 def test_packer_reserve_applies_to_raw_and_encoded_candidates(self):
  data=self.fixture()
  data['next.elf']=b'\x7fELF'+b'x'*2044
  data['next.json']=json.dumps({'type':'application','file_name':'next.elf'}).encode()
  boot=json.loads(data['boot.json']);boot['app_capabilities'].append({'manifest':'next.json'})
  data['boot.json']=json.dumps(boot).encode()
  attempts=[]
  def pack(entries,size):
   self.assertEqual(size,12345)
   attempts.append({p for p in entries if data[p]!=entries[p]})
   if len(attempts[-1])<2:raise ValueError('Current bootfs lacks SPIFFS free-block reserve')
  stored,record=fit(data,12345,pack)
  self.assertEqual(attempts,[set(),{'default.elf'},{'default.elf','next.elf'}])
  self.assertEqual(record['selected'],['default.elf','next.elf'])
  self.assertTrue(record['canonical_recovery_verified'])
  self.assertEqual(stored['mirror.elf'],data['mirror.elf'])
 def test_only_exact_capacity_errors_retry(self):
  for error in (ValueError('Current bootfs independent round trip differs'),
                ValueError('Unexpected free-block reserve mismatch'),
                RuntimeError('Current bootfs lacks SPIFFS free-block reserve')):
   def broken(entries,size):raise error
   with self.assertRaises(type(error)) as caught:fit(self.fixture(),12345,broken)
   self.assertIs(caught.exception,error)
if __name__=='__main__':unittest.main()
