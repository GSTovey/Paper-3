#!/usr/bin/env python3
"""Fixed TLS HTTP workloads for the separately hosted New York target."""
import asyncio
import hashlib
import json
import ssl
import random
from pathlib import Path
import time

import tornado.httpserver
import tornado.web
import tornado.websocket

ROOT = Path('/srv/paper3-target')
BLOB = ROOT/'data/fixed-10m.bin'


class Ping(tornado.web.RequestHandler):
    def get(self):
        self.set_header('Cache-Control','no-store')
        self.write({'ok':True,'epoch':time.time(),'sequence':self.get_query_argument('seq','')})


class FixedFile(tornado.web.RequestHandler):
    async def get(self):
        size = BLOB.stat().st_size
        start, end = 0, size-1
        header = self.request.headers.get('Range')
        if header:
            import re
            match = re.fullmatch(r'bytes=(\d+)-(\d*)',header)
            if not match:
                raise tornado.web.HTTPError(416)
            start = int(match[1])
            end = min(int(match[2]) if match[2] else size-1,size-1)
            if start> end or start>=size:
                raise tornado.web.HTTPError(416)
            self.set_status(206)
            self.set_header('Content-Range',f'bytes {start}-{end}/{size}')
        self.set_header('Content-Type','application/octet-stream')
        self.set_header('Accept-Ranges','bytes')
        self.set_header('Content-Length',end-start+1)
        self.set_header('Cache-Control','no-store')
        with BLOB.open('rb') as handle:
            handle.seek(start)
            remaining = end-start+1
            while remaining:
                data = handle.read(min(65536,remaining))
                if not data:
                    raise RuntimeError('fixed target file truncated')
                self.write(data)
                await self.flush()
                remaining -= len(data)


class Messages(tornado.websocket.WebSocketHandler):
    def check_origin(self, origin):
        return True

    def open(self):
        self.rng = random.Random(int(self.get_query_argument('seed')))
        self.sequence = 0
        self.closed_event = asyncio.Event()
        self.push_task = asyncio.create_task(self.push_messages())

    async def push_messages(self):
        try:
            while not self.closed_event.is_set():
                delay = self.rng.expovariate(1/6)
                await asyncio.sleep(delay)
                if self.closed_event.is_set():
                    break
                size = max(50, min(4000, int(self.rng.lognormvariate(6, 1))))
                payload = ''.join(self.rng.choices('abcdefghijklmnopqrstuvwxyz0123456789', k=size))
                message = {'type':'push', 'seq':self.sequence, 'payload':payload,
                           'sha256':hashlib.sha256(payload.encode()).hexdigest()}
                await self.write_message(json.dumps(message))
                self.sequence += 1
        except (asyncio.CancelledError, tornado.websocket.WebSocketClosedError):
            pass

    async def on_message(self, message):
        data = json.loads(message)
        if data.get('type') == 'ping':
            await self.write_message(json.dumps({'type':'pong', 'seq':data['seq']}))
            return
        if data.get('type') != 'message':
            self.close(1003, 'invalid message type')
            return
        payload = data['payload']
        if hashlib.sha256(payload.encode()).hexdigest() != data.get('sha256'):
            self.close(1007, 'content verification failed')
            return
        # A compact acknowledgement fits in 64 application bytes.
        await self.write_message(json.dumps({'type':'ack', 'seq':data['seq'],
            'h':hashlib.sha256(payload.encode()).hexdigest()[:16]}, separators=(',',':')))

    def on_close(self):
        if hasattr(self, 'closed_event'):
            self.closed_event.set()
            self.push_task.cancel()


async def main():
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.load_cert_chain(ROOT/'certs/server.crt',ROOT/'certs/server.key')
    application = tornado.web.Application([(r'/ping',Ping),(r'/fixed-10m.bin',FixedFile),
                                           (r'/ws',Messages)])
    server = tornado.httpserver.HTTPServer(application,ssl_options=context,idle_connection_timeout=120)
    server.listen(443,address='0.0.0.0')
    await asyncio.Event().wait()


if __name__=='__main__':
    asyncio.run(main())
