#!/usr/bin/env python3
"""
HTTP File Server with WRITE support - Fixed Version
"""

import http.server
import os
import sys
from urllib.parse import unquote

BASE_DIR = r"D:\TRIPLET_AI"

class WriteHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format, *args):
        """توجيه السجلات إلى stderr بدلاً من stdout"""
        sys.stderr.write("%s - - [%s] %s\n" %
                         (self.address_string(),
                          self.log_date_time_string(),
                          format % args))

    def do_PUT(self):
        """معالجة طلبات الكتابة"""
        path = unquote(self.path.lstrip('/'))
        filepath = os.path.join(BASE_DIR, path)
        
        # إنشاء المجلدات إذا لم تكن موجودة
        dir_path = os.path.dirname(filepath)
        if dir_path:
            os.makedirs(dir_path, exist_ok=True)
        
        content_length = int(self.headers.get('Content-Length', 0))
        body = self.rfile.read(content_length)
        
        try:
            with open(filepath, 'wb') as f:
                f.write(body)
            self.send_response(201)
            self.send_header('Content-Type', 'text/plain')
            self.send_header('Access-Control-Allow-Origin', '*')
            self.end_headers()
            self.wfile.write(b'OK - File written')
            sys.stderr.write(f"[+] Written: {filepath}\n")
        except Exception as e:
            self.send_response(500)
            self.end_headers()
            self.wfile.write(f'Error: {e}'.encode())
            sys.stderr.write(f"[!] Error: {e}\n")

    def do_DELETE(self):
        """معالجة طلبات الحذف"""
        path = unquote(self.path.lstrip('/'))
        filepath = os.path.join(BASE_DIR, path)
        
        try:
            if os.path.exists(filepath):
                os.remove(filepath)
                self.send_response(200)
                self.send_header('Access-Control-Allow-Origin', '*')
                self.end_headers()
                self.wfile.write(b'OK - Deleted')
                sys.stderr.write(f"[-] Deleted: {filepath}\n")
            else:
                self.send_response(404)
                self.send_header('Access-Control-Allow-Origin', '*')
                self.end_headers()
        except Exception as e:
            self.send_response(500)
            self.end_headers()
            sys.stderr.write(f"[!] Delete Error: {e}\n")

    def do_OPTIONS(self):
        """معالجة طلبات CORS preflight"""
        self.send_response(200)
        self.send_header('Access-Control-Allow-Origin', '*')
        self.send_header('Access-Control-Allow-Methods', 'GET, PUT, DELETE, OPTIONS')
        self.send_header('Access-Control-Allow-Headers', '*')
        self.end_headers()

    def end_headers(self):
        self.send_header('Access-Control-Allow-Origin', '*')
        super().end_headers()

if __name__ == '__main__':
    os.chdir(BASE_DIR)
    server = http.server.HTTPServer(('0.0.0.0', 8000), WriteHandler)
    sys.stderr.write(f"[*] Server running on port 8000\n")
    sys.stderr.write(f"[*] Base: {BASE_DIR}\n")
    server.serve_forever()