#!/usr/bin/env python3
"""Execute W1-W5 or a twelve-visit steady session through a local SOCKS port."""
import concurrent.futures
import hashlib
from html.parser import HTMLParser
import json
import os
from pathlib import Path
import random
import sys
import threading
import time
from urllib.parse import urljoin, urlparse

import requests

HEADERS = {'User-Agent':'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36',
           'Accept':'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
           'Accept-Language':'en-US,en;q=0.9','Connection':'close'}


def session(port, persistent=False):
    client = requests.Session()
    client.trust_env = False
    client.proxies = {'http':f'socks5h://127.0.0.1:{port}','https':f'socks5h://127.0.0.1:{port}'}
    client.headers.update(HEADERS)
    if persistent:
        client.headers['Connection'] = 'keep-alive'
    return client


def fetch(client, url, verify=True, cap=2097152, headers=None):
    start = time.time()
    result = {'url':url,'start_epoch':start}
    body = bytearray()
    try:
        with client.get(url,timeout=(20,30),stream=True,allow_redirects=True,
                        verify=verify,headers=headers) as response:
            for chunk in response.iter_content(16384):
                body.extend(chunk)
                if len(body)>=cap:
                    break
            result.update(status=response.status_code,body_bytes=len(body),body_capped=len(body)>=cap,
                          url=response.url,application_ok=200<=response.status_code<400,
                          content_type=response.headers.get('Content-Type',''),
                          redirects=[{'url':r.url,'status':r.status_code} for r in response.history],
                          sha256=hashlib.sha256(body).hexdigest())
    except Exception as error:
        result.update(application_ok=False,error=type(error).__name__+': '+str(error)[:400])
    result['end_epoch'] = time.time()
    result['duration_seconds'] = result['end_epoch']-start
    return result,bytes(body)


class Resources(HTMLParser):
    def __init__(self):
        super().__init__()
        self.urls = []

    def handle_starttag(self, tag, attributes):
        attrs = dict(attributes)
        if tag in ['img','script','source','iframe'] and attrs.get('src'):
            self.urls.append(attrs['src'])
        if tag=='link' and attrs.get('href') and attrs.get('rel','').lower() in ['stylesheet','icon','preload']:
            self.urls.append(attrs['href'])


def streaming(port, verify):
    start = time.monotonic()
    sessions = []
    local = threading.local()
    guard = threading.Lock()
    def request(index):
        if not hasattr(local,'client'):
            local.client = session(port,persistent=True)
            with guard:
                sessions.append(local.client)
        offset = (index%40)*262144
        result,_ = fetch(local.client,'https://64.176.214.176/fixed-10m.bin',verify=verify,
                         cap=262145,headers={'Range':f'bytes={offset}-{offset+262143}'})
        result['scheduled_offset_seconds'] = index
        result['application_ok'] &= result.get('status')==206 and result.get('body_bytes')==262144
        return result
    try:
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            futures = []
            for index in range(60):
                time.sleep(max(0,start+index-time.monotonic()))
                futures.append(pool.submit(request,index))
            records = [future.result() for future in futures]
        return {'application_ok':len(records)==60 and all(r['application_ok'] for r in records),
                'requests':records,'request_count':len(records),'session_duration_seconds':time.monotonic()-start,
                'dispatch_policy':'one 256KiB range per second; pool of at most four persistent HTTP connections'}
    finally:
        for client in sessions:
            client.close()


def execute(port, url, spec):
    kind = spec.get('workload','W1')
    target = 'https://64.176.214.176'
    verify = spec.get('target_certificate',True)
    if kind=='W5':
        return streaming(port,verify)
    with session(port,persistent=kind in ['W4','W5']) as client:
        if kind=='W1':
            result,_ = fetch(client,url)
            return result
        if kind=='probe':
            result,body = fetch(client,'https://check.torproject.org/api/ip')
            if result.get('application_ok'):
                result['tor_check'] = json.loads(body)
                result['application_ok'] &= result['tor_check'].get('IsTor')==spec['expected_tor']
                if not spec['expected_tor'] and spec.get('expected_exit_ip'):
                    result['application_ok'] &= result['tor_check'].get('IP')==spec['expected_exit_ip']
            return result
        if kind=='W2':
            result,body = fetch(client,url)
            if not result.get('application_ok'):
                return result
            parser = Resources()
            parser.feed(body.decode('utf-8',errors='replace'))
            urls = []
            for resource in parser.urls:
                absolute = urljoin(result['url'],resource)
                if urlparse(absolute).scheme in ['http','https'] and urlparse(absolute).netloc==urlparse(result['url']).netloc and absolute not in urls:
                    urls.append(absolute)
                if len(urls)==10:
                    break
            def load(resource):
                with session(port) as child:
                    return fetch(child,resource)[0]
            with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
                resources = list(pool.map(load,urls))
            result['resources'] = resources
            result['resource_successes'] = sum(r.get('application_ok',False) for r in resources)
            result['application_ok'] &= len(resources)>0 and all(r.get('application_ok',False) for r in resources)
            return result
        if kind=='W3':
            result,_ = fetch(client,target+'/fixed-10m.bin',verify=verify,cap=10485761)
            result['application_ok'] &= result.get('body_bytes')==10485760 and result.get('sha256')==spec['target_content_sha256']
            return result
        if kind=='W4':
            start = time.monotonic()
            rng = random.Random(spec['seed'])
            records = []
            while time.monotonic()-start<60:
                response,body = fetch(client,target+f'/ping?seq={len(records)}',verify=verify,cap=65536)
                if response.get('application_ok'):
                    response['application_ok'] &= json.loads(body).get('ok',False)
                records.append(response)
                if not response.get('application_ok'):
                    break
                time.sleep(min(rng.uniform(2,5),max(0,60-(time.monotonic()-start))))
            return {'application_ok':len(records)>=10 and all(r.get('application_ok',False) for r in records),
                    'requests':records,'request_count':len(records),'session_duration_seconds':time.monotonic()-start}
        if kind=='steady':
            rng = random.Random(spec['seed'])
            visits = []
            for index,domain in enumerate(spec['sites']):
                if index:
                    time.sleep(rng.uniform(5,30))
                result,_ = fetch(client,'https://'+domain)
                result.update(domain=domain,visit_index=index)
                visits.append(result)
            return {'application_ok':len(visits)==12 and all(v.get('application_ok',False) for v in visits),
                    'visits':visits,'successful_visits':sum(v.get('application_ok',False) for v in visits)}
    raise ValueError('unknown workload '+kind)


def main():
    port = int(sys.argv[1])
    url = sys.argv[2]
    spec = json.loads(os.environ.get('PAPER3_WORKLOAD_SPEC','{}'))
    start = time.monotonic()
    try:
        result = execute(port,url,spec)
    except Exception as error:
        result = {'application_ok':False,'error':type(error).__name__+': '+str(error)[:500]}
    result['workload_type'] = spec.get('workload','W1')
    result['duration_seconds'] = time.monotonic()-start
    print(json.dumps(result),flush=True)


if __name__=='__main__':
    main()
