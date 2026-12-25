import os,webbrowser
from werkzeug.serving import make_server
from app import app
import scheduler
if __name__=='__main__':
    for port in range(8080,8090):
        try:
            server=make_server('127.0.0.1',port,app,threaded=True)
            break
        except SystemExit:continue
    else:raise RuntimeError('8080-8089 端口都被占用，请检查以前启动的窗口')
    url=f'http://127.0.0.1:{port}/'
    print('食材招标已启动，浏览器地址',url,flush=True)
    print('使用期间请保留窗口。若忘记初始密码，可查看本目录的 .local/admin_password。',flush=True)
    scheduler.start_scheduler()
    try:webbrowser.open(url)
    except Exception:pass
    server.serve_forever()
