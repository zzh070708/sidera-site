#!/usr/bin/env python3
"""SIDERA 本地服务器。

只绑定 127.0.0.1（同机可访问，局域网不可达）。存在的理由只有一个：
浏览器只在 http(s) / localhost 这类安全上下文里允许 getUserMedia，
双击 index.html（file://）时摄像头与 MediaPipe 都会被浏览器直接拒绝。

用法：双击项目根目录的「启动 星阑归序.bat」，或在命令行执行
    py -3 _tools/serve.py
"""
import http.server
import os
import sys
import threading
import webbrowser

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class Handler(http.server.SimpleHTTPRequestHandler):
    # MediaPipe 需要正确的 MIME：.mjs 不是 text/plain，.wasm 必须是 application/wasm
    extensions_map = {
        '': 'application/octet-stream',
        '.html': 'text/html; charset=utf-8',
        '.js': 'text/javascript; charset=utf-8',
        '.mjs': 'text/javascript; charset=utf-8',
        '.css': 'text/css; charset=utf-8',
        '.json': 'application/json; charset=utf-8',
        '.wasm': 'application/wasm',
        '.task': 'application/octet-stream',
        '.png': 'image/png',
        '.jpg': 'image/jpeg',
        '.svg': 'image/svg+xml',
        '.ico': 'image/x-icon',
        '.woff2': 'font/woff2',
    }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=ROOT, **kwargs)

    def log_message(self, fmt, *args):
        pass

    def list_directory(self, path):
        # 不暴露目录清单
        self.send_error(404, 'Not found')
        return None

    def do_GET(self):
        # 只认本机地址：挡住 DNS rebinding（外部域名解析到 127.0.0.1 后借浏览器读本机）
        port = self.server.server_port
        host = (self.headers.get('Host') or '').lower()
        if host not in ('127.0.0.1:%d' % port, 'localhost:%d' % port):
            self.send_error(403, 'Forbidden')
            return
        super().do_GET()

    def end_headers(self):
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('X-Frame-Options', 'DENY')
        self.send_header('Cross-Origin-Resource-Policy', 'same-origin')
        self.send_header('Referrer-Policy', 'no-referrer')
        super().end_headers()


def main():
    if hasattr(sys.stdout, 'reconfigure'):
        try:
            sys.stdout.reconfigure(encoding='utf-8', errors='replace')
        except Exception:
            pass

    httpd = None
    port = 0
    for candidate in range(8765, 8826):
        try:
            httpd = http.server.ThreadingHTTPServer(('127.0.0.1', candidate), Handler)
            port = candidate
            break
        except OSError:
            continue
    if httpd is None:
        print('没有可用端口（8765-8825 全被占用）。')
        return 1

    url = 'http://127.0.0.1:%d/index.html' % port
    print('SIDERA 已在本机启动：' + url)
    print('手势只在 127.0.0.1 上可用（浏览器要求安全上下文）。')
    print('关闭这个窗口即停止服务器。')
    if '--no-browser' not in sys.argv:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()
    return 0


if __name__ == '__main__':
    sys.exit(main())
