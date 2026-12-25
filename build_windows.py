from pathlib import Path
import sys,zipfile
base=Path(sys.prefix)
with zipfile.ZipFile("FoodTender-Windows-x64.zip","w",zipfile.ZIP_DEFLATED,compresslevel=3) as z:
 def add(path,rel):
  if not path.is_file() or path.suffix in {'.pyc','.pyo','.pdb'} or '__pycache__' in path.parts:return
  z.write(path,'runtime/'+str(rel).replace(chr(92),'/'))
 for name in ['python.exe','python312.dll','python3.dll','vcruntime140.dll','vcruntime140_1.dll','LICENSE.txt']:add(base/name,name)
 for path in (base/'DLLs').iterdir():
  if path.suffix in ('.pyd','.dll') and not path.name.startswith(('_test','_tkinter','tcl','tk')):add(path,path.relative_to(base))
 for path in (base/'Lib').iterdir():
  if path.name in ('site-packages','ensurepip','tkinter','turtledemo','idlelib','test','__pycache__'):continue
  for f in ([path] if path.is_file() else path.rglob('*')):
   if 'test' not in f.parts and 'tests' not in f.parts:add(f,f.relative_to(base))
 for path in Path('packages').rglob('*'):
  if 'bin' not in path.parts:add(path,Path('packages')/path.relative_to('packages'))
 z.writestr('runtime/python312._pth','Lib\nDLLs\npackages\n..\n')
 assert any('flask/__init__.py' in f for f in z.namelist())

 for file in "app.py analyst.py desk.py cloud.py collector.py db.py delivery.py notifier.py reach.py scheduler.py sources.py launch.py test_v3.py test_v4.py test_v41.py templates/base.html templates/index.html templates/login.html templates/settings.html templates/desk.html static/app.css static/app.js static/desk.js 使用说明.txt README.md TESTING.md requirements.txt".split():
  z.write(file,file)
 z.write("portable.bat","start.bat")
with zipfile.ZipFile("FoodTender-Windows-x64.zip") as archive:
 assert archive.testzip() is None
 archive.extractall("smoke")
