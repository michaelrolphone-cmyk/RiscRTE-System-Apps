#!/usr/bin/env python3
"""Three-way inventory/authority regression; no device-specific composition."""
import copy, json, unittest
from compose_shared_app_cohort import apply,encode,safe
class Merge(unittest.TestCase):
 def base(self):
  return {'boot.json':encode({'drivers':[{'manifest':'scene/manifest.json','bindings':[]}],
   'app_capabilities':[{'manifest':'files.json','grants':[]},{'manifest':'viewer.json','grants':[]}],
   'namespace_map':{'private':61}}),'files.elf':b'old-files','viewer.elf':b'old-viewer','private/data':b'saved'}
 def edit(self,base,role):
  out=dict(base);out[role+'.elf']=role.encode()
  b=json.loads(out['boot.json'])
  next(r for r in b['app_capabilities'] if r['manifest']==role+'.json')['grants']=[{'capability':'ui.'+role,'api':1,'instance_id':0}]
  b['drivers'].append({'manifest':role+'/manifest.json','bindings':[]});out['boot.json']=encode(b)
  return out
 def test_disjoint_commute(self):
  b=self.base();a=self.edit(b,'files');v=self.edit(b,'viewer')
  x=apply(b,apply(b,b,a),v);y=apply(b,apply(b,b,v),a)
  self.assertEqual({k:v for k,v in x.items() if k!='boot.json'},{k:v for k,v in y.items() if k!='boot.json'})
  xb=json.loads(x['boot.json']);yb=json.loads(y['boot.json'])
  self.assertEqual(xb['app_capabilities'],yb['app_capabilities'])
  self.assertEqual(sorted(xb['drivers'],key=lambda r:r['manifest']),sorted(yb['drivers'],key=lambda r:r['manifest']))
  self.assertEqual(x['private/data'],b'saved');self.assertEqual(xb['namespace_map'],{'private':61})
 def test_same_delta_idempotent(self):
  b=self.base();a=self.edit(b,'files');self.assertEqual(apply(b,a,a),a)
 def test_conflicting_bytes_refused(self):
  b=self.base()
  with self.assertRaises(ValueError):apply(b,{**b,'files.elf':b'first'},{**b,'files.elf':b'second'})
 def test_conflicting_grants_refused(self):
  b=self.base();a=self.edit(b,'files');v=self.edit(b,'files')
  j=json.loads(v['boot.json']);j['app_capabilities'][0]['grants'][0]['instance_id']=9;v['boot.json']=encode(j)
  with self.assertRaises(ValueError):apply(b,a,v)
 def test_deletion_preserved(self):
  b=self.base();a=dict(b);del a['files.elf'];self.assertNotIn('files.elf',apply(b,b,a))
 def test_unrelated_boot_conflict(self):
  b=self.base();a=dict(b);v=dict(b)
  for d,n in ((a,62),(v,63)):
   j=json.loads(d['boot.json']);j['namespace_map']['private']=n;d['boot.json']=encode(j)
  with self.assertRaises(ValueError):apply(b,a,v)
 def test_duplicate_rows_rejected(self):
  b=self.base();a=dict(b);j=json.loads(a['boot.json']);j['drivers']*=2;a['boot.json']=encode(j)
  with self.assertRaises(ValueError):apply(b,b,a)
 def test_same_driver_multiple_hardware_instances(self):
  b=self.base();j=json.loads(b['boot.json'])
  j['drivers']=[{'manifest':'bus/manifest.json','instance_id':1,'bindings':[]},{'manifest':'bus/manifest.json','instance_id':2,'bindings':[]}]
  b['boot.json']=encode(j);a=dict(b);v=dict(b)
  ja=copy.deepcopy(j);ja['drivers'][0]['bindings']=[{'capability':'one','instance_id':1,'api':1}];a['boot.json']=encode(ja)
  jv=copy.deepcopy(j);jv['drivers'][1]['bindings']=[{'capability':'two','instance_id':2,'api':1}];v['boot.json']=encode(jv)
  out=json.loads(apply(b,apply(b,b,a),v)['boot.json'])
  self.assertEqual(out['drivers'],[ja['drivers'][0],jv['drivers'][1]])
 def test_unsafe_paths(self):
  for n in ('../x','/absolute','a/../../b','a\\b',''):
   with self.assertRaises(ValueError):safe(n)

class ResidentMerge(unittest.TestCase):
 def base(self):
  return {'boot.json':encode({'default_app':'default.elf','resident_shell':{
   'api':1,'host':'default.elf','foreground':['calculator.elf'],
   'legacy':['files.elf','settings.elf']},'namespace_map':{'private':61}}),
   'files.elf':b'old-files','settings.elf':b'old-settings','private/data':b'saved'}
 def modify(self,base,change):
  out=dict(base);boot=json.loads(out['boot.json']);change(boot)
  out['boot.json']=encode(boot);return out
 def convert(self,base,name):
  def change(boot):
   policy=boot['resident_shell'];policy['legacy'].remove(name)
   policy['foreground'].append(name)
  out=self.modify(base,change);out[name]=b'shared-'+name.encode();return out
 def policy(self,entries):return json.loads(entries['boot.json'])['resident_shell']
 def test_independent_conversions_preserve_both_apps(self):
  b=self.base();files=self.convert(b,'files.elf');settings=self.convert(b,'settings.elf')
  result=apply(b,apply(b,b,files),settings)
  self.assertEqual(self.policy(result),{'api':1,'host':'default.elf',
   'foreground':['calculator.elf','files.elf','settings.elf'],'legacy':[]})
  self.assertEqual(result['files.elf'],files['files.elf'])
  self.assertEqual(result['settings.elf'],settings['settings.elf'])
  self.assertEqual(result['private/data'],b'saved')
  self.assertEqual(json.loads(result['boot.json'])['namespace_map'],{'private':61})
 def test_independent_conversion_order_preserves_membership(self):
  b=self.base();a=self.convert(b,'files.elf');c=self.convert(b,'settings.elf')
  left=self.policy(apply(b,apply(b,b,a),c));right=self.policy(apply(b,apply(b,b,c),a))
  self.assertEqual(set(left['foreground']),set(right['foreground']))
  self.assertEqual(left['host'],right['host']);self.assertEqual(left['legacy'],right['legacy'])
 def test_same_conversion_is_idempotent(self):
  b=self.base();a=self.convert(b,'files.elf');self.assertEqual(apply(b,a,a),a)
 def test_role_removal_conflicts_with_conversion(self):
  b=self.base();a=self.convert(b,'files.elf')
  c=self.modify(b,lambda j:j['resident_shell']['legacy'].remove('files.elf'))
  for current,proposed in ((a,c),(c,a)):
   with self.assertRaisesRegex(ValueError,'Conflicting resident role files.elf'):apply(b,current,proposed)
 def test_new_conflicting_role_is_refused(self):
  b=self.base()
  a=self.modify(b,lambda j:j['resident_shell']['foreground'].append('new.elf'))
  c=self.modify(b,lambda j:j['resident_shell']['legacy'].append('new.elf'))
  with self.assertRaisesRegex(ValueError,'Conflicting resident role'):apply(b,a,c)
 def test_host_replacement_and_app_conversion_compose(self):
  b=self.base();a=self.convert(b,'files.elf')
  def change(j):j['default_app']='home.elf';j['resident_shell']['host']='home.elf'
  c=self.modify(b,change);p=self.policy(apply(b,a,c))
  self.assertEqual(p['host'],'home.elf');self.assertIn('files.elf',p['foreground'])
 def test_competing_host_replacements_refused(self):
  b=self.base()
  def replacement(name):return self.modify(b,lambda j:j['resident_shell'].update(host=name))
  with self.assertRaisesRegex(ValueError,'exactly one host'):apply(b,replacement('a.elf'),replacement('b.elf'))
 def test_policy_removal_conflicts_with_conversion(self):
  b=self.base();a=self.convert(b,'files.elf');c=self.modify(b,lambda j:j.pop('resident_shell'))
  for current,proposed in ((a,c),(c,a)):
   with self.assertRaisesRegex(ValueError,'Conflicting boot field'):apply(b,current,proposed)
 def test_initial_resident_deployments_can_compose(self):
  b=self.base();b=self.modify(b,lambda j:j.pop('resident_shell'))
  def add(name):return self.modify(b,lambda j:j.update(resident_shell={'api':1,'host':'default.elf','foreground':[name]}))
  p=self.policy(apply(b,add('files.elf'),add('settings.elf')))
  self.assertEqual(p,{'api':1,'host':'default.elf','foreground':['files.elf','settings.elf']})
 def test_empty_optional_list_removal_preserved(self):
  b=self.base();b=self.modify(b,lambda j:j['resident_shell'].update(legacy=[]))
  a=self.modify(b,lambda j:j['resident_shell'].pop('legacy'))
  self.assertEqual(apply(b,b,a),a);self.assertEqual(apply(b,a,a),a)
 def test_duplicate_and_cross_role_paths_refused(self):
  b=self.base()
  for field,name in [('foreground','calculator.elf'),('legacy','files.elf'),('foreground','files.elf'),('legacy','default.elf')]:
   with self.subTest(field=field,name=name):
    a=self.modify(b,lambda j:j['resident_shell'][field].append(name))
    with self.assertRaisesRegex(ValueError,'Duplicate or overlapping'):apply(b,b,a)
 def test_invalid_policy_schema_and_paths_refused(self):
  b=self.base()
  for change in [lambda j:j['resident_shell'].update(api=True),lambda j:j['resident_shell'].update(api=2),
   lambda j:j['resident_shell'].update(foreground=[]),lambda j:j['resident_shell'].update(foreground='files.elf'),
   lambda j:j['resident_shell'].update(future_field=1),lambda j:j.update(resident_shell=None)]:
   a=self.modify(b,change)
   with self.assertRaises(ValueError):apply(b,b,a)
  for path in ['../other.elf','/other.elf','./other.elf','a//other.elf','.','nul\x00.elf',
   'a b.elf','a:bad.elf','caf\u00e9.elf','a\nb.elf',False,193*'a']:
   with self.subTest(path=path):
    a=self.modify(b,lambda j:j['resident_shell']['foreground'].append(path))
    with self.assertRaises(ValueError):apply(b,b,a)
if __name__=='__main__':unittest.main()
