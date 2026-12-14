"""Compile a complete semantic view into a namespaced relocatable object.
This is one application, not embedded secondary ELFs. View recipes retain their
feature flags and adapters; shared Home owns their Quick controller sources.
Ordinary frozen view builds do not import this shared-only helper.
"""
import hashlib,json,pathlib,subprocess
ROOT=pathlib.Path(__file__).resolve().parents[1]
QUICK_SOURCES=('quick_actions.c','quick_render.c','quick_session.c')

def canonical_quick_sources(sources):
 """Select one owning Quick source per component without modifying a recipe."""
 sources=[pathlib.Path(source) for source in sources]
 records={}
 for name in QUICK_SOURCES:
  matches=[index for index,source in enumerate(sources) if source.name==name]
  if len(matches)!=1:raise ValueError('Shared Home requires exactly one Quick source '+name)
  index=matches[0];requested=sources[index]
  selected=(ROOT/'lib/PortableApps/src'/name).resolve()
  if not selected.is_file():raise ValueError('Missing canonical shared Home Quick source '+name)
  sources[index]=selected
  records[name]={'requested':str(requested),'selected':str(selected),'sha256':hashlib.sha256(selected.read_bytes()).hexdigest()}
 return sources,records

def verify_shared_quick_sources(faces,overview):
 """Bind both materialized view receipts to the same current owning sources."""
 identity={}
 for prefix,receipt in (('home_faces_',faces),('home_overview_',overview)):
  if receipt.get('prefix')!=prefix:raise ValueError('Unexpected shared Home view receipt')
  selected=receipt.get('canonical_quick_sources',{})
  if set(selected)!=set(QUICK_SOURCES):raise ValueError('Incomplete shared Home Quick source receipt')
  for name in QUICK_SOURCES:
   source=(ROOT/'lib/PortableApps/src'/name).resolve();digest=hashlib.sha256(source.read_bytes()).hexdigest()
   record=selected[name]
   commands=[command for command in receipt.get('commands',[]) if '-c' in command and str(source) in command]
   if record.get('selected')!=str(source) or record.get('sha256')!=digest or receipt.get('sources',{}).get(str(source))!=digest or len(commands)!=1:
    raise ValueError('Shared Home Quick source identity differs for '+prefix+name)
   identity[source.relative_to(ROOT).as_posix()]=digest
 return identity

def emit_view(compiler,output,prefix,flags,includes,sources):
 output=pathlib.Path(output);output.mkdir(parents=True,exist_ok=False)
 if prefix not in ('home_faces_','home_overview_'):raise ValueError('semantic view prefix required')
 # Watch's --shared-system imports this helper only for --shared-view-output.
 # Resolve its pinned staged copies here; its ordinary build and staging tree
 # remain untouched. Both semantic views compile the same controller sources.
 sources,quick_sources=canonical_quick_sources(sources)
 compiler=str(compiler);tool=compiler.removesuffix('gcc')
 # Optimize within each complete semantic view, then materialize ordinary ELF
 # before namespacing. Never rename or combine compiler IR across views.
 compile_flags=[f for f in flags if f!='-flto' and not f.startswith('-Wl,')]
 objects=[];commands=[]
 for index,source in enumerate(sources):
  source=pathlib.Path(source);obj=output/(str(index)+'.o')
  if source.suffix=='.o':
   # Prebuilt objects are accepted only from the same owning invocation recipe.
   obj.write_bytes(source.read_bytes())
  else:
   language='-std=c++11' if source.suffix in ('.cpp','.cc') else '-std=c11'
   cc=tool+'g++' if source.suffix in ('.cpp','.cc') else compiler
   command=[cc,language,'-Os','-fPIC','-mtext-section-literals','-mlongcalls','-fvisibility=hidden','-ffreestanding','-fno-builtin','-ffunction-sections','-fdata-sections','-flto','-Wall','-Wextra','-Werror',*compile_flags,*['-I'+str(p) for p in includes],'-MMD','-MF',str(output/(str(index)+'.d')),'-c',str(source),'-o',str(obj)]
   subprocess.run(command,check=True);commands.append(command)
  objects.append(obj)
 aggregate=output/'view-unprefixed.o'
 command=[compiler,'-flto','-flinker-output=nolto-rel','-nostdlib','-nostartfiles','-r',*map(str,objects),'-o',str(aggregate)]
 subprocess.run(command,check=True);commands.append(command)
 sections=subprocess.check_output([tool+'readelf','-SW',str(aggregate)],text=True)
 if '.gnu.lto_' in sections:raise ValueError('View namespace input still contains compiler IR')
 (output/'materialized-sections.txt').write_text(sections)
 symbols=subprocess.check_output([tool+'nm','--defined-only','--extern-only',str(aggregate)],text=True)
 names=sorted({line.split()[-1] for line in symbols.splitlines() if len(line.split())>=3})
 if 'app_main' not in names:raise ValueError('view lacks application controller')
 mapping=output/'symbols.map';mapping.write_text(''.join(name+' '+prefix+name+'\n' for name in names))
 target=output/'view.o';subprocess.run([tool+'objcopy','--redefine-syms='+str(mapping),str(aggregate),str(target)],check=True)
 unresolved=subprocess.check_output([tool+'nm','--undefined-only',str(target)],text=True)
 dependencies=set()
 for dep in output.glob('*.d'):
  text=dep.read_text().replace('\\\n',' ')
  dependencies.update(pathlib.Path(p) for p in text.split(':',1)[1].split() if pathlib.Path(p).is_file())
 receipt={'optimization':'per-view-lto-materialized-nolto-rel','compiled_headers_sha256':{str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(dependencies)},'prefix':prefix,'commands':commands,'defined_symbols':names,'undefined_symbols':unresolved.splitlines(),'object_sha256':hashlib.sha256(target.read_bytes()).hexdigest(),'sources':{str(p):hashlib.sha256(pathlib.Path(p).read_bytes()).hexdigest() for p in sources},'canonical_quick_sources':quick_sources,'compiler':subprocess.check_output([compiler,'--version'],text=True)}
 (output/'view.json').write_text(json.dumps(receipt,indent=2)+'\n');return target

def emit_command(command,output,prefix):
 """Consume the owning recipe's exact compiler argv, not a second source list."""
 compiler=command[0];flags=[];includes=[];sources=[];skip=False
 for arg in command[1:]:
  if skip:skip=False;continue
  if arg=='-o':skip=True;continue
  if arg in ('-shared','-nostdlib','-nostartfiles') or arg.startswith('-std=') or arg.startswith('-l') or arg.startswith('-Wl,'):continue
  if arg.startswith('-I'):includes.append(arg[2:])
  elif pathlib.Path(arg).suffix in ('.c','.cpp','.cc','.o'):sources.append(pathlib.Path(arg))
  else:flags.append(arg)
 return emit_view(compiler,output,prefix,flags,includes,sources)
