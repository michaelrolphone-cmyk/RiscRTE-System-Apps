#!/usr/bin/env python3
"""Exercise shared-only Quick source selection and real host view compilation."""
import copy,json,pathlib,shutil,subprocess,tempfile,unittest
from shared_home_objects import ROOT,QUICK_SOURCES,canonical_quick_sources,emit_view,verify_shared_quick_sources

class SharedQuickSources(unittest.TestCase):
 def staged(self,root):
  staged=root/'frozen';staged.mkdir()
  sources=[]
  for name in QUICK_SOURCES:
   source=staged/name
   source.write_text('#error Frozen Quick source must not compile in shared Home\n')
   sources.append(source)
  return sources

 def test_selection_preserves_frozen_inputs_and_other_sources(self):
  with tempfile.TemporaryDirectory() as temp:
   root=pathlib.Path(temp);sources=self.staged(root)
   adapter=root/'adapter.c';adapter.write_text('void app_main(void) {}\n')
   requested=[adapter,*sources];original=list(requested)
   frozen={source:source.read_bytes() for source in requested}
   selected,receipt=canonical_quick_sources(requested)
   self.assertEqual(requested,original)
   self.assertEqual({source:source.read_bytes() for source in requested},frozen)
   self.assertEqual(selected[0],adapter)
   for name,source in zip(QUICK_SOURCES,sources):
    self.assertEqual(receipt[name]['requested'],str(source))
    self.assertEqual(receipt[name]['selected'],str((ROOT/'lib/PortableApps/src'/name).resolve()))

 def test_missing_or_duplicate_components_refused(self):
  with tempfile.TemporaryDirectory() as temp:
   sources=self.staged(pathlib.Path(temp))
   for index in range(len(sources)):
    with self.subTest(component=sources[index].name):
     with self.assertRaisesRegex(ValueError,'exactly one Quick source'):
      canonical_quick_sources(sources[:index]+sources[index+1:])
     with self.assertRaisesRegex(ValueError,'exactly one Quick source'):
      canonical_quick_sources([*sources,sources[index]])

 def test_both_real_views_compile_canonical_sources_and_bind_receipts(self):
  # The actual shared helper compiles, materializes LTO and namespaces each
  # view using host GCC. Only the two Xtensa machine options are removed;
  # this is source/build-contract evidence, not a target firmware build.
  with tempfile.TemporaryDirectory() as temp:
   root=pathlib.Path(temp);sources=self.staged(root)
   frozen={source:source.read_bytes() for source in sources}
   compiler=root/'host-gcc'
   gcc=shutil.which('gcc')
   self.assertIsNotNone(gcc)
   compiler.write_text('#!/usr/bin/env python3\nimport os,sys\nargs=[a for a in sys.argv[1:] if a not in ("-mtext-section-literals","-mlongcalls")]\nos.execv('+repr(gcc)+',['+repr(gcc)+',*args])\n')
   compiler.chmod(0o755)
   for tool in ('nm','readelf','objcopy'):
    path=shutil.which(tool);self.assertIsNotNone(path)
    (root/('host-'+tool)).symlink_to(path)
   app=root/'entry.c'
   app.write_text('#include "PortableQuickSession.h"\nvoid app_main(void) { pqa_session state; pqa_session_init(&state); }\n')
   receipts=[]
   for prefix,flags in (
     ('home_faces_',['-DPORTABLE_WATCH_NATIVE_HEIGHT','-DWATCH_CONTEXTS_CLIENT']),
     ('home_overview_',['-DPORTABLE_PAPER_TRANSITIONS','-DPORTABLE_CONTEXTS_CLIENT'])):
    output=root/prefix
    emit_view(compiler,output,prefix,flags,[ROOT/'lib/PortableApps/include'],[app,*sources])
    receipt=json.loads((output/'view.json').read_text());receipts.append(receipt)
    self.assertIn('pqa_session_init',receipt['defined_symbols'])
    symbols=subprocess.check_output([str(root/'host-nm'),'--defined-only',str(output/'view.o')],text=True)
    self.assertIn(prefix+'pqa_session_init',symbols)
   identity=verify_shared_quick_sources(*receipts)
   self.assertEqual(set(identity),{'lib/PortableApps/src/'+name for name in QUICK_SOURCES})
   self.assertEqual({source:source.read_bytes() for source in sources},frozen)
   for fault in ('missing','stale','wrong-source','uncompiled','wrong-view'):
    altered=copy.deepcopy(receipts)
    row=altered[1]['canonical_quick_sources']['quick_session.c']
    if fault=='missing':del altered[1]['canonical_quick_sources']['quick_session.c']
    elif fault=='stale':row['sha256']='0'*64
    elif fault=='wrong-source':row['selected']=str(sources[-1])
    elif fault=='uncompiled':altered[1]['commands']=[]
    else:altered[1]['prefix']='home_faces_'
    with self.subTest(fault=fault),self.assertRaises(ValueError):verify_shared_quick_sources(*altered)

if __name__=='__main__':unittest.main()
