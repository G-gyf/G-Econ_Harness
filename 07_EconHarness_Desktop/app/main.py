import sys,os,traceback,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.dont_write_bytecode=True
sys.path.insert(0,str(ROOT/'runtime/ui'))
log=(ROOT/'workspace/startup.log').open('a',encoding='utf-8',buffering=1)
sys.stdout=sys.stderr=log
try:
    from service import Service
    import webview
    smoke='--smoke' in sys.argv
    api=Service(ROOT/'tests/gui' if smoke else ROOT/'workspace')
    if smoke:api._folder(ROOT/'tests')
    html=(ROOT/'app/index.html').read_text('utf-8-sig').replace('/*WORKSHEET*/',(ROOT/'app/worksheet.js').read_text('utf-8-sig'))
    w=webview.create_window('EconHarness',html=html,width=1320,height=856,min_size=(920,640),background_color='#FBFCFE',js_api=api,zoomable=True)
    def ready():
        print('EconHarness desktop loaded',os.getpid(),time.strftime('%Y-%m-%d %H:%M:%S'))
    w.events.loaded += ready
    def test():
        if not smoke:return
        try:
            sys.path.insert(0,str(ROOT/'tests'))
            import window_check
            window_check.run(w)
        except Exception:traceback.print_exc()
        finally:w.destroy()
    webview.start(test,gui='edgechromium',private_mode=True,storage_path=str(ROOT/'workspace/webview'))
except Exception:
    traceback.print_exc()
    if '--smoke' not in sys.argv:
        import ctypes
        ctypes.windll.user32.MessageBoxW(0,'窗口启动失败，请查看 workspace/startup.log。','EconHarness',16)
    sys.exit(1)
