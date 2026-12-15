#!/usr/bin/env python3
"""Application-only W4 multi-site, WebSocket and RSS/Atom collection workers."""
import hashlib
from html.parser import HTMLParser
import json
import math
import os
from pathlib import Path
import random
import ssl
import sys
import time
from urllib.parse import urljoin, urlparse
import xml.etree.ElementTree as ET

import requests
from functools import lru_cache

if '/mnt/data/zcx/Tor_crawl/code' not in sys.path:
    sys.path.append('/mnt/data/zcx/Tor_crawl/code')
import paper3_workload_client as original


def digest(content):
    return hashlib.sha256(content).hexdigest()


@lru_cache(maxsize=1024)
def registered(host):
    from paper3_supplement_sites import registered_domain
    text=Path('/mnt/data/zcx/Tor_crawl/data/recapture-v3/registry/site_sources/public_suffix_list.dat').read_text()
    lines=[s.strip() for s in text.splitlines() if s.strip() and not s.startswith('//')]
    rules={s for s in lines if not s.startswith('!')}
    exceptions={s[1:] for s in lines if s.startswith('!')}
    return registered_domain(host,rules,exceptions)


def same_site_resource(domain,url):
    host=urlparse(url).hostname
    if not host:return False
    expected=registered(domain) or domain.lower().rstrip('.')
    observed=registered(host) or host.lower().rstrip('.')
    return observed==expected


def get(client, url, limit, headers=None, verify=True):
    started = time.monotonic()
    for connection_attempt in range(2):
        try:
            with client.get(url, headers=headers, timeout=(15, 20), stream=True,
                            verify=verify, allow_redirects=True) as response:
                connection = getattr(response.raw, '_connection', None)
                sock = getattr(connection, 'sock', None)
                local = sock.getsockname() if sock else None
                content = bytearray()
                for chunk in response.iter_content(8192):
                    content.extend(chunk)
                    if len(content) > limit:
                        raise ValueError('response exceeds workload byte limit')
                record = {
                    'status': response.status_code, 'bytes': len(content), 'sha256': digest(content),
                    'duration_seconds': time.monotonic()-started, 'url': response.url,
                    'connection_local': list(local) if local else None,
                    'etag': response.headers.get('ETag'),
                    'last_modified': response.headers.get('Last-Modified'),
                    'content_type': response.headers.get('Content-Type', ''),
                    'application_ok': 200 <= response.status_code < 300,
                    'connection_retry_count': connection_attempt,
                }
                return record, bytes(content)
        except requests.ConnectionError:
            # A peer can close an idle keep-alive socket before the next GET.
            # Retry this idempotent request once on a fresh connection.
            if connection_attempt:
                raise


def connection_stats(records):
    endpoints = [tuple(row['connection_local']) for row in records if row.get('connection_local')]
    reconnects = sum(a != b for a, b in zip(endpoints, endpoints[1:]))
    reused = sum(a == b for a, b in zip(endpoints, endpoints[1:]))
    return {
        'reconnect_count': reconnects,
        'connection_evidence_count': len(endpoints),
        'keepalive_reuse_rate': reused/max(1, len(records)-1),
        'reconnect_flag': reconnects > 3,
    }


def w4_multi(port, spec):
    rng = random.Random(spec['seed'])
    seconds = spec.get('duration_seconds', 60)
    records = []
    drift = False
    deadline = time.monotonic()+seconds
    with original.session(port, persistent=True) as client:
        while time.monotonic() < deadline:
            record, content = get(client, spec['url'], 32768,
                                  headers={'Cache-Control':'no-cache'})
            record['application_ok'] &= 200 <= record['status'] < 300
            record['application_ok'] &= 'html' not in record['content_type'].lower()
            if spec.get('reference_bytes') is not None:
                unchanged = (len(content) == spec['reference_bytes']
                             or record['sha256'] == spec.get('reference_sha256'))
                if not unchanged and urlparse(spec['url']).path == '/robots.txt':
                    reference = spec['reference_bytes']
                    unchanged = abs(len(content)-reference) <= max(64, math.ceil(.1*reference))
                    drift |= unchanged
                record['application_ok'] &= unchanged
            records.append(record)
            if not record['application_ok']:
                break
            time.sleep(min(rng.uniform(2, 5), max(0, deadline-time.monotonic())))
    minimum = spec.get('minimum_requests', 10)
    return {'application_ok':len(records) >= minimum and all(r['application_ok'] for r in records),
            'requests':records, 'request_count':len(records), 'content_drift':drift,
            **connection_stats(records)}


def valid_feed(content):
    try:
        root = ET.fromstring(content)
    except ET.ParseError:
        return False
    tag = root.tag.rsplit('}', 1)[-1].lower()
    return tag in {'rss', 'feed', 'rdf'}


def feed_poll(port, spec):
    rng = random.Random(spec['seed'])
    seconds = spec.get('duration_seconds', 90)
    started = time.monotonic()
    deadline = started+seconds
    records = []
    headers = {}
    valid_first = False
    conditional = False
    with original.session(port, persistent=True) as client:
        while time.monotonic() < deadline:
            requested_at = time.monotonic()
            record, body = get(client, spec['url'], 131072, headers=headers)
            record['conditional_sent'] = bool(headers)
            record['feed_valid'] = valid_feed(body) if record['status'] == 200 else record['status'] == 304
            record['application_ok'] = record['status'] in (200, 304) and record['feed_valid']
            if not records:
                valid_first = record['status'] == 200 and record['feed_valid']
            conditional |= record['status'] == 304
            if record.get('etag'):
                headers['If-None-Match'] = record['etag']
            if record.get('last_modified'):
                headers['If-Modified-Since'] = record['last_modified']
            records.append(record)
            next_request = min(deadline, requested_at+rng.uniform(6, 10))
            time.sleep(max(0, next_request-time.monotonic()))
    elapsed = time.monotonic()-started
    return {'application_ok':valid_first and elapsed>=seconds
                and sum(r['application_ok'] for r in records) >= spec.get('minimum_requests',8),
            'requests':records, 'request_count':len(records), 'conditional_support':conditional,
            'session_duration_seconds':elapsed,
            **connection_stats(records)}


class FeedLinks(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = []

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        href=attributes.get('href','')
        path=urlparse(href).path.rstrip('/')
        blog_home=(path.endswith('/blog') or (urlparse(href).hostname or '').startswith('blog.') and not path)
        if tag=='a' and (any(marker in href.lower() for marker in ['rss','atom','/feed']) or blog_home):
            self.links.append(href)
            return
        if tag != 'link':
            return
        if 'alternate' in attributes.get('rel', '').lower().split() and (
                any(kind in attributes.get('type','').lower() for kind in ['rss','atom'])
                or any(marker in href.lower() for marker in ['rss','atom','feed'])):
            if href:self.links.append(href)


def feed_discover(port, spec):
    home = 'https://'+spec['domain']
    candidates = [spec['feed_url']] if spec.get('feed_url') else list(spec.get('feed_urls',[]))
    revision=spec.get('locator_revision',2)
    errors = []
    checks = []
    started=time.monotonic()
    with original.session(port, persistent=True) as client:
        if not candidates:
            try:
                # A large HTML homepage can still advertise a small feed in
                # its head. Retain the bounded prefix for URL discovery.
                response, body = original.fetch(client,home,cap=2097152)
                parser = FeedLinks()
                parser.feed(body.decode('utf-8', errors='replace'))
                links=[urljoin(response['url'],href) for href in parser.links]
                blogs=[url for url in links if urlparse(url).path.rstrip('/').endswith('/blog')
                       or (urlparse(url).hostname or '').startswith('blog.') and not urlparse(url).path.rstrip('/')]
                candidates.extend(url for url in links if url not in blogs)
                candidates.extend(home+path for path in ['/feed','/rss.xml','/atom.xml'])
                candidates.extend(blogs[:2])
            except Exception as error:
                errors.append(str(error)[:150])
            if not candidates:candidates.extend(home+path for path in ['/feed','/rss.xml','/atom.xml'])
        visited=set();landings=0
        index=0
        while index<len(candidates) and len(visited)<16:
            if time.monotonic()-started>110:
                errors.append('application discovery deadline exceeded')
                break
            url=candidates[index];index+=1
            if url in visited:continue
            visited.add(url)
            if urlparse(url).scheme not in {'http','https'}:
                continue
            if not same_site_resource(spec['domain'],url):
                continue
            try:
                record, content = get(client,url,2097152)
                feed_ok=len(content)<=131072 and valid_feed(content)
                checks.append({'url':record['url'],'status':record['status'],
                               'feed_valid':feed_ok if record['status']==200 else False,
                               'feed_size_ok':len(content)<=131072})
                if (record['status'] == 200 and feed_ok and same_site_resource(spec['domain'],record['url'])):
                    headers = {}
                    if record['etag']:headers['If-None-Match']=record['etag']
                    if record['last_modified']:headers['If-Modified-Since']=record['last_modified']
                    conditional,_ = get(client,record['url'],131072,headers=headers)
                    return {'application_ok':True,'url':record['url'],
                        'conditional_support':conditional['status']==304,
                        'reference_bytes':len(content),'reference_sha256':digest(content),
                        'discovery_revision':revision}
                if (not spec.get('feed_url') and landings<2 and 'html' in record['content_type'].lower()
                        and same_site_resource(spec['domain'],record['url'])):
                    parser=FeedLinks();parser.feed(content.decode('utf-8',errors='replace'))
                    links=[urljoin(record['url'],href) for href in parser.links]
                    candidates[index:index]=links
                    landings+=1
            except Exception as error:
                errors.append(str(error)[:150])
    return {'application_ok':False,'error':'no_valid_same_registered_domain_feed',
            'errors':errors[-5:],'candidate_checks':checks,'discovery_revision':revision}


def websocket_messages(port, spec):
    import websocket
    # Separate deterministic streams for client traffic and server pushes.
    rng = random.Random(spec['seed'] ^ 0x434c49454e54)
    certificate = spec['target_certificate']
    connection = websocket.create_connection(
        'wss://64.176.214.176/ws?seed='+str(spec['seed']), timeout=15,
        http_proxy_host='127.0.0.1', http_proxy_port=port, proxy_type='socks5h',
        sslopt={'ca_certs':certificate,'cert_reqs':ssl.CERT_REQUIRED},
        enable_multithread=True)
    connection.settimeout(.2)
    started = time.monotonic()
    seconds = spec.get('duration_seconds',90)
    next_send = started
    next_ping = started+20
    sent = {}
    acknowledged = set()
    pushes = []
    pongs = set()
    validation_errors = []
    try:
        while time.monotonic()-started < seconds:
            now = time.monotonic()
            if now >= next_send:
                size = max(20,min(300,int(rng.lognormvariate(4.5,.7))))
                payload = ''.join(rng.choices('abcdefghijklmnopqrstuvwxyz0123456789',k=size))
                sequence = len(sent)
                sent[sequence] = digest(payload.encode())
                connection.send(json.dumps({'type':'message','seq':sequence,'payload':payload,
                                            'sha256':sent[sequence]}))
                next_send = now+max(.5,min(15,rng.expovariate(1/4)))
            if now >= next_ping:
                connection.send(json.dumps({'type':'ping','seq':int(now-started)}))
                next_ping = now+20
            try:
                message = connection.recv()
            except websocket.WebSocketTimeoutException:
                continue
            if not message:
                break
            data = json.loads(message)
            if data.get('type') == 'ack':
                sequence = data['seq']
                if len(message.encode()) > 64 or sent.get(sequence,'')[:16] != data.get('h'):
                    validation_errors.append('invalid acknowledgement')
                else:acknowledged.add(sequence)
            elif data.get('type') == 'push':
                if data.get('seq') != len(pushes) or digest(data['payload'].encode()) != data.get('sha256'):
                    validation_errors.append('invalid push content or sequence')
                else:pushes.append(data['seq'])
            elif data.get('type') == 'pong':
                pongs.add(data['seq'])
    finally:
        elapsed = time.monotonic()-started
        connection.close()
    return {'application_ok':elapsed >= 85 and len(acknowledged)>=10 and len(pushes)>=5
                and bool(pongs) and not validation_errors,
            'session_duration_seconds':elapsed,'request_count':len(sent),
            'acknowledged_messages':len(acknowledged),'push_messages':len(pushes),
            'push_sequence_contiguous':pushes == list(range(len(pushes))),
            'pong_count':len(pongs),'content_errors':validation_errors,'reconnect_count':0}


def execute(port, url, spec):
    kind = spec.get('workload')
    if kind == 'W2':
        result = original.execute(port, spec.get('url',url), spec)
        domain = spec.get('domain', urlparse(url).hostname)
        result['registered_domain_ok'] = same_site_resource(domain, result.get('url',url))
        result['application_ok'] = bool(result.get('application_ok')) and result['registered_domain_ok']
        return result
    if kind == 'W4' and spec.get('workload_variant') == 'multi_site':
        return w4_multi(port,spec)
    if kind == 'W6':return websocket_messages(port,spec)
    if kind == 'W7':return feed_poll(port,spec)
    if kind == 'feed_discover':return feed_discover(port,spec)
    return original.execute(port,url,spec)


def main():
    spec = json.loads(os.environ['PAPER3_WORKLOAD_SPEC'])
    start = time.monotonic()
    try:
        result = execute(int(sys.argv[1]),sys.argv[2],spec)
    except Exception as error:
        result = {'application_ok':False,'error':type(error).__name__+': '+str(error)[:400]}
    result.update(workload_type=spec.get('workload'),workload_variant=spec.get('workload_variant','default'),
                  duration_seconds=time.monotonic()-start)
    print(json.dumps(result),flush=True)


if __name__ == '__main__':main()
