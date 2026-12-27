"""Re-render the historical Qt corridor editor, with demonstration data only."""
from pathlib import Path
from types import ModuleType,SimpleNamespace
import os,subprocess,sys
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication,QWidget
R=Path(r'D:\RailScope'); historical='312c5ca'
def git(path):
 return subprocess.check_output(['git','-C',str(R),'show',historical+':'+path]).decode('utf8')
def load(m,s):
 mod=ModuleType(m);sys.modules[m]=mod;exec(compile(s,historical+':'+m,'exec'),mod.__dict__);return mod
theme=load('components',git('desktop/components.py'))
load('rail_lines','RESOLUTION_KEY="resolution"')
ui=load('corridor_ui',git('desktop/corridor_ui.py'))
def un(s):return s.encode('ascii').decode('unicode_escape')
labels={'a':un(r'\u5609\u5584\u5357'),'b':un(r'\u4e0a\u6d77\u8679\u6865'),'c':un(r'\u5b89\u4ead\u5317\u7ebf\u8def\u6240'),'d':un(r'\u82cf\u5dde')}
names={'x':un(r'\u6caa\u6606\u9ad8\u94c1'),'y':un(r'\u8679\u5b89\u8054\u7edc\u7ebf'),'z':un(r'\u6caa\u5b81\u57ce\u9645')}
lib=SimpleNamespace(lines={k:{'name':v} for k,v in names.items()},endpoint_label=labels.__getitem__)
seq=[{'node_id':'a'},{'line_id':'x'},{'node_id':'b'},{'line_id':'y'},{'node_id':'c'},{'line_id':'z'},{'node_id':'d'}]
route=dict(id='DEMO-LEGACY',name=un(r'\u793a\u4f8b\uff1a\u5609\u5584\u5357 \u2192 \u82cf\u5dde'),sequence=seq)
fake=SimpleNamespace(line_library=lambda **_:lib,rail_payload={'routes':[route]},directory=Path.cwd())
app=QApplication([])
from PySide6.QtGui import QFont,QFontDatabase
fid=QFontDatabase.addApplicationFont(r'C:\Windows\Fonts\msyh.ttc')
assert fid>=0
app.setFont(QFont(QFontDatabase.applicationFontFamilies(fid)[0],10))
app.setStyleSheet(theme.THEME)
w=QWidget();w.editor=fake
def save():
 win=app.activeModalWidget()
 if not win: raise RuntimeError('historical modal not opened')
 app.processEvents()
 table=win.findChild(ui.CorridorSequenceTable)
 assert table.rowCount()==4 and table.columnCount()==2
 assert [table.cellWidget(i,0).currentText() for i in range(4)]==list(labels.values())
 assert table.cellWidget(3,1).currentText()==''
 assert win.grab().save(str(Path.cwd()/'RailScope-v1-corridor-reconstruction.png'))
 print('historic widget rendered',flush=True)
 win.reject()
QTimer.singleShot(160,save)
ui.CorridorPanel.edit_table(w,'DEMO-LEGACY')
