#!/usr/bin/env python3
"""Coleta pública, sem desbloqueio de acesso ou descriptografia DRM."""
from __future__ import annotations
import argparse, concurrent.futures as cf, hashlib, html, json, os, re, subprocess, time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urljoin, urlsplit, urlunsplit
import xml.etree.ElementTree as ET
import requests
from bs4 import BeautifulSoup

BASE = 'https://canaisplayfm.shop/'
UA = 'Mozilla/5.0 (compatible; PlaylistPublica/1.0)'
MEDIA = re.compile(r'https?://[^\s\"\'<>\\]+\.(?:m3u8|mpd|mp4)(?:\?[^\s\"\'<>\\]*)?', re.I)
CONTROL = re.compile(r'^(?:mais postagens|carregar mais|mostrar mais|ver mais|próxim[ao]|proxim[ao]|next|load more)(?:\s.*)?$', re.I)
BLOCK = {401, 403, 406, 429, 451}


def now(): return datetime.now(timezone.utc).isoformat()
def clean(s): return re.sub(r'[\r\n\x00-\x1f\"]', ' ', str(s)).strip()
def ident(url): return hashlib.sha256(url.encode()).hexdigest()[:20]
def atomic(path, text):
    path = Path(path); path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + '.tmp'); temp.write_text(text, encoding='utf-8'); temp.replace(path)
def dump(path, obj): atomic(path, json.dumps(obj, ensure_ascii=False, indent=2))
def public_url(url):
    try:
        p = urlsplit(url)
        return p.scheme in ('http', 'https') and bool(p.hostname) and not p.username and not p.password
    except ValueError: return False


class FetchError(Exception): pass
class Blocked(FetchError): pass


def fetch(url, referer=None, method='GET', data=None):
    if not public_url(url): raise FetchError('URL inválida')
    for attempt in range(3):
        try:
            r = requests.request(method, url, data=data, headers={'User-Agent': UA, 'Referer': referer or BASE}, timeout=(10, 25))
            if r.status_code in BLOCK: raise Blocked(f'HTTP {r.status_code}')
            if r.status_code >= 500: raise FetchError(f'HTTP {r.status_code}')
            r.raise_for_status(); return r
        except Blocked: raise
        except (requests.RequestException, FetchError) as e:
            if attempt == 2: raise FetchError(str(e)[:180]) from e
            time.sleep(attempt + 1)


def local_url(url, base=BASE):
    u = urljoin(base, html.unescape(url)); p = urlsplit(u)
    # Sitemap da fonte aponta para seu domínio anterior. Não navegar para outra fonte.
    if p.hostname in {'canaisplay.shop', 'www.canaisplay.shop'}:
        p = p._replace(scheme='https', netloc=urlsplit(BASE).netloc)
    if p.hostname != urlsplit(BASE).hostname: return None
    return urlunsplit(p._replace(fragment=''))


def parse_listing(text, url):
    soup = BeautifulSoup(text, 'html.parser'); items = {}; links = set()
    for a in soup.select('a[rel~=bookmark], .item-wd > a[href], article h2 a[href], article h3 a[href]'):
        u = local_url(a.get('href', ''), url)
        if not u or u.rstrip('/') == BASE.rstrip('/'): continue
        box = a.find_parent(class_='item-wd') or a.find_parent('article') or a.parent
        cats = []
        for c in box.select('[rel~=cat], .cat-links a, .cat-links-wd a'):
            name = c.get_text(' ', strip=True)
            if name and name not in cats: cats.append(name)
        title = a.get_text(' ', strip=True)
        image = a.find('img')
        if not title and image: title = image.get('alt', '')
        if title: items[u] = {'page': u, 'name': title, 'categories': cats, 'logo': urljoin(url, image.get('src', '')) if image else ''}
    for a in soup.select('a[href]'):
        h = a.get('href', '')
        u = local_url(h, url)
        if not u or not public_url(u): continue
        p = urlsplit(u)
        if '/campeonatos/' in p.path or '/times/' in p.path or '/categoria/' in p.path or '/category/' in p.path:
            links.add(u)
        if 'next' in a.get('rel', []) or CONTROL.match(a.get_text(' ', strip=True)) or re.search(r'[?&](paged|page)=\d+|/page/\d+', h):
            links.add(u)
    dynamic = any(CONTROL.match(x.get_text(' ', strip=True)) and (not x.get('href') or not public_url(urljoin(url, x.get('href', '')))) for x in soup.select('button,a'))
    dynamic = dynamic or bool(soup.select('[data-next-page], .load-more, #load-more, .infinite-scroll'))
    return items, links, dynamic


def browser_listing(url):
    """Só para botões reais; navegação normal, sem evasão de bloqueios."""
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(user_agent=UA)
        response = page.goto(url, wait_until='domcontentloaded', timeout=45000)
        if response and response.status in BLOCK: browser.close(); raise Blocked(f'HTTP {response.status}')
        page.wait_for_timeout(1500)
        items, links, _ = parse_listing(page.content(), url)
        while True:
            controls = page.locator('button,a').filter(has_text=CONTROL)
            chosen = None
            for i in range(controls.count()):
                el = controls.nth(i)
                if el.is_visible() and el.is_enabled(): chosen = el; break
            if chosen is None: break
            href = chosen.get_attribute('href')
            if href and public_url(urljoin(page.url, href)):
                u = local_url(href, page.url)
                if u: links.add(u)
                break
            before = page.content(); old_url = page.url
            chosen.click(timeout=10000); page.wait_for_timeout(2000)
            current, nxt, _ = parse_listing(page.content(), page.url)
            new = set(current) - set(items); items.update(current); links.update(nxt)
            if page.url != old_url: continue
            if page.content() == before or not new:
                if chosen.is_visible() and chosen.is_enabled():
                    browser.close(); raise FetchError('Botão continua ativo sem carregar novos itens; coleta não comprovada')
                break
        browser.close(); return items, links


def crawl(workers=4, page_limit=0, item_limit=0):
    report = {'started': now(), 'complete': True, 'listing_pages': 0, 'errors': [], 'sitemap_items': 0}
    items, pending, seen = {}, {BASE}, set()
    try:
        xml = fetch(urljoin(BASE, 'sitemap.xml')).text
        # Sitemap complementar; páginas de categorias continuam sendo percorridas.
        todo = [(xml, 0)]; sitemap_seen = set()
        while todo:
            text, depth = todo.pop(); root = ET.fromstring(text)
            for node in root.iter():
                if not node.tag.endswith('}loc') and node.tag != 'loc': continue
                u = local_url(node.text or '')
                if not u: continue
                if root.tag.endswith('sitemapindex'):
                    if u not in sitemap_seen and depth < 8:
                        sitemap_seen.add(u); todo.append((fetch(u).text, depth + 1))
                    elif depth >= 8: raise FetchError('Sitemap recursivo excedeu 8 níveis')
                elif any(x in urlsplit(u).path for x in ('/campeonatos/', '/times/', '/category/', '/categoria/')):
                    pending.add(u)
                elif urlsplit(u).path.strip('/') and not u.endswith('.xml'):
                    items.setdefault(u, {'page': u, 'name': '', 'categories': [], 'logo': ''})
            report['sitemap_items'] = len(items)
    except Exception as e:
        report['errors'].append({'page': 'sitemap.xml', 'error': str(e)[:180]})
        report['complete'] = False
    try:
        data = fetch(urljoin(BASE, 'api'), method='POST', data={'action': 'getStreamings'}).json()
        for opt in data.get('data', {}).get('options', []):
            u = local_url(opt.get('slug', ''))
            if u: items[u] = {'page': u, 'name': opt.get('title', ''), 'categories': [], 'logo': ''}
    except Exception as e:
        report['errors'].append({'page': 'api', 'error': str(e)[:180]}); report['complete'] = False
    def listing(u):
        text = fetch(u).text
        found, nxt, dynamic = parse_listing(text, u)
        if dynamic:
            more, extra = browser_listing(u); found.update(more); nxt.update(extra)
        return found, nxt
    with cf.ThreadPoolExecutor(max_workers=workers) as pool:
        while pending:
            batch = sorted(pending - seen)
            if not batch: break
            if page_limit:
                left = page_limit - len(seen)
                if left <= 0: report['complete'] = False; break
                batch = batch[:left]
            pending.difference_update(batch); seen.update(batch)
            futures = {pool.submit(listing, u): u for u in batch}
            for f in cf.as_completed(futures):
                u = futures[f]; report['listing_pages'] += 1
                try:
                    found, nxt = f.result()
                    for key, value in found.items():
                        previous = items.get(key, {})
                        value['categories'] = list(dict.fromkeys(previous.get('categories', []) + value['categories']))
                        items[key] = value
                    pending.update(nxt - seen)
                except Exception as e:
                    report['complete'] = False; report['errors'].append({'page': u, 'error': str(e)[:180]})
            print(f"Catálogo: {len(seen)} páginas; {len(items)} itens", flush=True)
    # Teste limitado é explícito e jamais conta ausências como falhas.
    if item_limit:
        def priority(x):
            path = urlsplit(x['page']).path
            permanent = '24-horas' in path or bool(re.search(r'/assistir-[\w-]+-ao-vivo-(?:em-hd|hd|tv)', path))
            return (not permanent, x['page'])
        items = {x['page']: x for x in sorted(items.values(), key=priority)[:item_limit]}
        report['complete'] = False
    report['discovered'] = len(items); return items, report


def drm(text):
    return bool(re.search(r'ContentProtection|urn:uuid:|widevine|playready|SAMPLE-AES|KEYFORMAT\s*=\s*[\"\'](?!identity)', text, re.I))


def probe(url, referer):
    """Decodifica frames: HTTP 200 sozinho não comprova reprodução."""
    try:
        r = fetch(url, referer)
        if '.mpd' in urlsplit(url).path or '.m3u8' in urlsplit(url).path or '#EXTM3U' in r.text[:50]:
            if drm(r.text): return 'drm', 'Conteúdo protegido: excluído, sem descriptografia'
            if '#EXTM3U' not in r.text[:100] and '<MPD' not in r.text:
                return 'unknown', 'Resposta não é manifesto de mídia'
            # Examinar todas as variantes antes da decodificação.
            if '#EXT-X-STREAM-INF' in r.text:
                lines = r.text.splitlines()
                for i, line in enumerate(lines):
                    if line.startswith('#EXT-X-STREAM-INF') and i + 1 < len(lines):
                        variant = fetch(urljoin(url, lines[i + 1].strip()), referer).text
                        if drm(variant): return 'drm', 'Variante protegida'
        headers = f'User-Agent: {UA}\r\nReferer: {referer}\r\n'
        cmd = ['ffmpeg', '-hide_banner', '-loglevel', 'error', '-nostdin', '-rw_timeout', '15000000', '-headers', headers, '-i', url, '-map', '0:v:0', '-frames:v', '8', '-an', '-f', 'framemd5', 'pipe:1']
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=35)
        frames = [l for l in p.stdout.splitlines() if re.match(r'^\s*0,', l)]
        if len(frames) >= 8: return 'active', '8 frames de vídeo decodificados pelo FFmpeg'
        return 'unknown', p.stderr[-300:] or 'Não foi possível comprovar vídeo'
    except Blocked as e: return 'unknown', str(e)
    except FetchError as e:
        if '404' in str(e) or '410' in str(e): return 'inactive', str(e)
        return 'unknown', str(e)
    except (subprocess.TimeoutExpired, FileNotFoundError) as e: return 'unknown', str(e)[:200]
    except Exception as e: return 'unknown', str(e)[:200]


def browser_media(url, referer):
    from playwright.sync_api import sync_playwright
    candidates = set(); refs = {}
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(user_agent=UA)
        page = context.new_page()
        def request(req):
            if re.search(r'\.(m3u8|mpd)(?:[?]|$)', req.url, re.I):
                candidates.add(req.url); refs[req.url] = req.headers.get('referer', referer)
        page.on('request', request)
        try:
            response = page.goto(url, referer=referer, wait_until='domcontentloaded', timeout=35000)
            if response and response.status in BLOCK: raise Blocked(f'HTTP {response.status}')
            page.wait_for_timeout(5000)
            for frame in page.frames:
                for el in frame.locator('video,source').all():
                    src = el.get_attribute('src')
                    if src and public_url(urljoin(frame.url, src)):
                        u = urljoin(frame.url, src); candidates.add(u); refs[u] = frame.url
                buttons = frame.locator('button[aria-label*="Play"], .vjs-big-play-button, .jw-icon-display')
                if buttons.count() and buttons.first.is_visible():
                    try: buttons.first.click(timeout=2500)
                    except Exception: pass
            page.wait_for_timeout(3000)
        finally: browser.close()
    return [(u, refs.get(u, referer)) for u in sorted(candidates)]


def resolve(item, use_browser=True):
    result = dict(item); result.update(status='unknown', reason='Nenhum link de mídia encontrado', candidates=[])
    try:
        r = fetch(item['page']); soup = BeautifulSoup(r.text, 'html.parser')
        title = soup.select_one('h1, .title-post, .title-single, .entry-title')
        if title: result['name'] = title.get_text(' ', strip=True)
        if not result['name']:
            result['name'] = re.split(r'\s+[⋆|]\s+', soup.title.get_text(' ', strip=True))[0] if soup.title else item['page']
        if re.search(r'página não encontrada|page not found', result['name'], re.I):
            result.update(status='inactive', reason='Página não encontrada (soft 404)'); return result
        cats = [a.get_text(' ', strip=True) for a in soup.select('.cat-links-wd a,.cat-links a,[rel~=category]') if not a.find_parent(class_='item-wd')]
        if not result['categories']: result['categories'] = list(dict.fromkeys(cats))
        candidates = [(html.unescape(x), item['page']) for x in MEDIA.findall(r.text.replace('\\/', '/'))]
        embeds = []
        for el in soup.select('video[src],source[src],iframe[src],[data-url]'):
            raw = el.get('data-url') or el.get('src', '')
            u = urljoin(item['page'], raw)
            if not public_url(u) or any(x in u for x in ('contador.php', 'waust.at', 'whos.amung.us')): continue
            if el.name in ('video', 'source') or re.search(r'\.(m3u8|mpd|mp4)(?:[?]|$)', u): candidates.append((u, item['page']))
            elif u not in embeds: embeds.append(u)
        for embed in embeds:
            try:
                text = fetch(embed, item['page']).text
                candidates += [(html.unescape(x), embed) for x in MEDIA.findall(text.replace('\\/', '/'))]
                if use_browser: candidates += browser_media(embed, item['page'])
            except Exception as e: result['reason'] = 'Player: ' + str(e)[:180]
        if use_browser and not candidates and not embeds and ('<video' in r.text or 'getStreaming' in r.text):
            candidates += browser_media(item['page'], BASE)
        dedup = list(dict.fromkeys(candidates)); evidence = []
        for u, ref in dedup:
            status, reason = probe(u, ref)
            evidence.append({'url': u, 'referer': ref, 'status': status, 'reason': reason})
            if status == 'active':
                result.update(status='active', reason=reason, stream=u, referer=ref); break
        result['candidates'] = evidence
        if result['status'] != 'active' and evidence:
            statuses = {x['status'] for x in evidence}
            result['status'] = 'drm' if statuses == {'drm'} else 'inactive' if statuses == {'inactive'} else 'unknown'
            result['reason'] = '; '.join(x['reason'] for x in evidence)[:500]
    except FetchError as e:
        result['reason'] = str(e)
        if '404' in str(e) or '410' in str(e): result['status'] = 'inactive'
    except Exception as e: result['reason'] = str(e)[:250]
    return result


def update_state(old, observations, complete):
    state = json.loads(json.dumps(old)); removed = []; stamp = now()
    for page, item in observations.items():
        key = ident(page); prev = state.get(key)
        if item['status'] == 'active':
            state[key] = {**(prev or {}), **item, 'failures': 0, 'last_success': stamp, 'suppressed_drm': False}
        elif prev:
            prev['last_check'] = stamp; prev['last_status'] = item['status']
            # Incompletude e bloqueios nunca contam como indisponibilidade definitiva.
            if complete and item['status'] == 'inactive': prev['failures'] = prev.get('failures', 0) + 1
            if item['status'] == 'drm':
                # Não publicar um endereço que agora foi identificado como protegido.
                prev['suppressed_drm'] = True
            if prev.get('failures', 0) >= 6: removed.append(key)
    if complete:
        for key, prev in state.items():
            if prev['page'] not in observations:
                prev['failures'] = prev.get('failures', 0) + 1; prev['last_status'] = 'absent'
                if prev['failures'] >= 6: removed.append(key)
    for key in set(removed): state.pop(key, None)
    return state, list(set(removed))


def playlist(state):
    lines = ['#EXTM3U', '#EXTENC:UTF-8']
    entries = []
    for key, item in state.items():
        if not item.get('stream') or item.get('suppressed_drm'): continue
        cats = item.get('categories') or ['Sem categoria na fonte']
        # Uma entrada por categoria preserva todos os rótulos sem inventar combinações.
        for category in dict.fromkeys(cats): entries.append((category, item['name'], key, item))
    for category, name, key, item in sorted(entries, key=lambda x: (x[0].casefold(), x[1].casefold(), x[2])):
        lines += [f'#EXTINF:-1 tvg-id="{key}" tvg-name="{clean(name)}" tvg-logo="{clean(item.get("logo", ""))}" group-title="{clean(category)}",{clean(name)}', '#EXTGRP:' + clean(category), '#EXTVLCOPT:http-user-agent=' + UA, '#EXTVLCOPT:http-referrer=' + clean(item.get('referer', BASE)), item['stream']]
    return '\n'.join(lines) + '\n'


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--workers', type=int, default=4)
    ap.add_argument('--page-limit', type=int, default=0, help='0 = sem limite; limite torna coleta incompleta')
    ap.add_argument('--item-limit', type=int, default=0, help='Só para teste; não contar ausências')
    ap.add_argument('--no-browser', action='store_true')
    ap.add_argument('--data-dir', default='data')
    args = ap.parse_args(); directory = Path(args.data_dir); directory.mkdir(parents=True, exist_ok=True)
    old = json.loads((directory/'estado.json').read_text(encoding='utf-8')) if (directory/'estado.json').exists() else {}
    items, report = crawl(max(1, min(args.workers, 6)), args.page_limit, args.item_limit)
    observations = {}
    # No teste limitado, não reprocessar o estado inteiro. No modo integral, verificar também os mantidos.
    if not args.item_limit:
        for prev in old.values(): items.setdefault(prev['page'], {k: prev.get(k, '') for k in ('page','name','categories','logo')})
    with cf.ThreadPoolExecutor(max_workers=max(1, min(args.workers, 6))) as pool:
        futures = {pool.submit(resolve, item, not args.no_browser): page for page, item in items.items()}
        for f in cf.as_completed(futures):
            page = futures[f]; observations[page] = f.result()
            n = len(observations)
            if n % 25 == 0 or n == len(items): print(f'Players examinados: {n}/{len(items)}', flush=True)
    # Apagão: nenhum sucesso e estado anterior existente => preservar contadores e playlist.
    active = sum(x['status'] == 'active' for x in observations.values())
    if old and not active: report['complete'] = False; report['outage_guard'] = True
    state, removed = update_state(old, observations, report['complete'])
    report.update(finished=now(), tested=len(observations), active=active, inactive=sum(x['status']=='inactive' for x in observations.values()), unknown=sum(x['status']=='unknown' for x in observations.values()), drm=sum(x['status']=='drm' for x in observations.values()), maintained=len(state), removed=len(removed), observations=list(observations.values()))
    dump(directory/'estado.json', state)
    dump(directory/'catalogo.json', list(items.values()))
    dump(directory/'relatorio.json', report)
    output = playlist(state)
    if state or not old: atomic(directory/'lista.m3u', output)
    print(json.dumps({k:v for k,v in report.items() if k not in ('errors','observations')}, ensure_ascii=False, indent=2))

if __name__ == '__main__': main()
