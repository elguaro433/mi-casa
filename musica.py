# Mi Música — avisos de canciones nuevas (20/12/2026). Lo arranca casa.py en un hilo aparte: si esto falla, Mi Casa sigue igual.
#   python musica.py prueba  → enseña quién tiene los avisos puestos y qué hay de nuevo; NO manda ni apunta nada
#
# Cada móvil (solo Emmanuel y Elibel) guarda en la nube familiar, CIFRADO, dónde mandarle los avisos y a quién sigue:
#   appdata/musica-avisos-<persona> → moviles.<id> = {cifrado, fecha}. Solo se abre con Familia\.informes_clave_privada.pem (este PC).
# El PC mira en Apple los lanzamientos de esos cantantes (cada 8 h, de 10:00 a 21:59) y manda la notificación con push.py.
# También deja a cada móvil los últimos vídeos de los canales de sus cantantes («Nuevo en YouTube»), en appdata/musica-youtube-<persona>.
# En appdata/musica-avisos-pc deja la hora de la última revisión y el resultado de la prueba, para que la app lo enseñe.
import base64, calendar, hashlib, json, os, re, sys, time, unicodedata, urllib.error, urllib.parse, urllib.request

AQUI = os.path.dirname(os.path.abspath(__file__))
LLAVE = os.path.join(AQUI, '..', '..', 'Familia', '.informes_clave_privada.pem')
ESTADO = os.path.join(AQUI, 'musica_estado.json')          # fuera de git: qué se ha avisado ya
# Ojo: Mi Música guarda en su carpeta de siempre (la misma que _utiles\informes_nube.js), que NO es la de .clave_familiar_id.
# El id de la carpeta de Mi Música vive en .nube_musica_id, fuera de git (este repositorio es público).
with open(os.path.join(AQUI, '.nube_musica_id'), encoding='ascii') as _f: _ID = _f.read().strip()
if not re.fullmatch(r'[0-9a-f]{64}', _ID): raise ValueError('.nube_musica_id no vale')
NUBE = 'https://firestore.googleapis.com/v1/projects/familia-diaz-gonzalez/databases/(default)/documents/familias/' + _ID + '/appdata/'
PERSONAS = ('emmanuel', 'elibel', 'emiliano', 'alejandro')
# Los niños: nada explícito, ni títulos feos, ni avisos por la noche. (La app vuelve a filtrar los vídeos con su propia lista.)
NINOS = ('emiliano', 'alejandro')
FEAS = re.compile(r'\b(sexo|sexy|sex|xxx|porno?|twerk\w*|perreo|bellaqu\w*|putas?|puto|putaria|mierda|fuck\w*|shit|bitch\w*|nigga|verga|culo|cabron\w*|pendej\w*|drogas?|weed|marihuana|gore|buceta|caralho|safad\w*|novinh\w*|explicit\w*)\b')
def hora_buena(yo): return yo not in NINOS or 10 <= time.localtime().tm_hour < 20
# La ruta de la nube la puede escribir cualquiera: solo se manda a los servicios de avisos de verdad.
SERVICIOS = re.compile(r'^https://([a-z0-9-]+\.)*(push\.apple\.com|fcm\.googleapis\.com|push\.services\.mozilla\.com|notify\.windows\.com)/', re.I)
CADA, DE, A, DIAS = 8 * 3600, 10, 22, 10                    # cada cuánto se mira, entre qué horas y cuántos días cuenta como nuevo
NO = re.compile(r'karaoke|tribut|sped[ -]?up|slowed|nightcore|instrumental|\b8d\b', re.I)

def norm(t):
    t = unicodedata.normalize('NFD', str(t or '').lower())
    return re.sub(r'[^\w]+', ' ', ''.join(c for c in t if not unicodedata.combining(c))).strip()
def titulo_limpio(t): return re.sub(r'\s*-\s*(Single|EP)$', '', str(t or ''), flags=re.I).strip()

# ── Nube ──
def _pide(url, metodo='GET', cuerpo=None, plazo=20):
    req = urllib.request.Request(url, data=json.dumps(cuerpo).encode() if cuerpo is not None else None, method=metodo,
                                 headers={'Content-Type': 'application/json', 'User-Agent': 'Mozilla/5.0 (casa)'})
    with urllib.request.urlopen(req, timeout=plazo) as r: return json.load(r)
def moviles(yo):
    """{id: cifrado} de los móviles de esa persona con los avisos puestos."""
    try: d = _pide(NUBE + 'musica-avisos-' + yo)
    except urllib.error.HTTPError as e:
        if e.code == 404: return {}
        raise
    m = d.get('fields', {}).get('moviles', {}).get('mapValue', {}).get('fields', {})
    return {k: v.get('mapValue', {}).get('fields', {}).get('cifrado', {}).get('stringValue', '') for k, v in list(m.items())[:8]}
def quitar_movil(yo, mid): _pide(NUBE + 'musica-avisos-%s?updateMask.fieldPaths=moviles.%s' % (yo, urllib.parse.quote(mid)), 'PATCH', {'fields': {}})
def contar_a_la_app(yo, **datos):
    q = '&'.join('updateMask.fieldPaths=%s.%s' % (yo, k) for k in datos)
    f = {k: {'integerValue': str(int(v))} for k, v in datos.items()}
    _pide(NUBE + 'musica-avisos-pc?' + q, 'PATCH', {'fields': {yo: {'mapValue': {'fields': f}}}})

def descifrar(c):
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import padding
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    v, llave, iv, datos = c.split('.')
    if v != 'v1': raise ValueError('formato desconocido')
    priv = serialization.load_pem_private_key(open(LLAVE, 'rb').read(), None)
    aes = priv.decrypt(base64.b64decode(llave), padding.OAEP(mgf=padding.MGF1(hashes.SHA256()), algorithm=hashes.SHA256(), label=None))
    return json.loads(AESGCM(aes).decrypt(base64.b64decode(iv), base64.b64decode(datos), None))
def leer_movil(yo, cifrado):
    """Datos del móvil, o None si no valen."""
    p = descifrar(cifrado)
    if p.get('persona') != yo or not SERVICIOS.match(str(p.get('endpoint', ''))) or not p.get('p256dh') or not p.get('auth'): return None
    p['k'] = str(p.get('k') or '')[:60]
    p['cantantes'] = [str(x)[:60] for x in (p.get('cantantes') or []) if str(x).strip()][:15]
    return p

# ── Apple ──
def apple(url):
    for intento in (1, 2):
        try: r = _pide(url); time.sleep(PAUSA); return r
        except urllib.error.HTTPError as e:
            if intento == 2 or e.code not in (403, 429, 503): raise
            time.sleep(PAUSA * 15)                              # Apple pide calma (unas 20 preguntas por minuto)
PAUSA = 4
def id_cantante(nombre, est):
    ids = est.setdefault('ids', {}); k = norm(nombre); g = ids.get(k)
    if g and time.time() - g['t'] < (60 if g['id'] else 7) * 86400: return g['id']
    d = apple('https://itunes.apple.com/search?term=%s&entity=musicArtist&limit=6&country=es' % urllib.parse.quote(nombre))
    r = [x for x in d.get('results', []) if x.get('artistId') and norm(x.get('artistName')) == k]   # solo si se llama IGUAL
    ids[k] = {'id': r[0]['artistId'] if r else 0, 't': time.time()}
    return ids[k]['id']
def lanzamientos(aid):
    """Discos y canciones ya publicados de ese cantante: [(id, título, cantante, fecha, canciones, apto para niños)]"""
    d = apple('https://itunes.apple.com/lookup?id=%d&entity=album&sort=recent&limit=12&country=es' % aid)
    out = []
    for x in d.get('results', []):
        if x.get('wrapperType') != 'collection' or not x.get('releaseDate') or NO.search(x.get('collectionName', '')): continue
        try: f = time.mktime(time.strptime(x['releaseDate'][:10], '%Y-%m-%d'))
        except ValueError: continue
        if f > time.time(): continue                            # anunciado pero aún sin salir: ya se avisará ese día
        out.append((x['collectionId'], titulo_limpio(x.get('collectionName')), x.get('artistName', ''), f, int(x.get('trackCount') or 1),
                    x.get('collectionExplicitness') == 'notExplicit' and not FEAS.search(norm(x.get('collectionName')))))
    return out

# ── YouTube: últimos vídeos de los canales de los cantantes. Usa el canal público de noticias (RSS) de YouTube: sin cuenta ni clave ──
PIPED = ('https://api.piped.private.coffee', 'https://pipedapi.ducks.party')          # solo para saber cuál es el canal (una vez cada 60 días)
def _por_curl(url):
    """El Python de Windows no se fía de algunos certificados que Windows sí conoce: se pide con el curl de Windows."""
    import subprocess
    r = subprocess.run(['curl', '-sS', '-f', '-m', '20', '-A', 'Mozilla/5.0 (casa)', url], capture_output=True, timeout=30,
                       creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    if r.returncode: raise OSError('curl %d %s' % (r.returncode, r.stderr.decode('utf-8', 'ignore').strip()[:90]))
    return json.loads(r.stdout)
def canal_youtube(nombre, est):
    g = est.setdefault('canales', {}).get(norm(nombre))
    if g and time.time() - g['t'] < (60 if g['id'] else 5) * 86400: return g['id']
    lista, mal = None, []
    for como in (_pide, _por_curl):
        for h in PIPED:
            try: lista = como(h + '/search?q=%s&filter=channels' % urllib.parse.quote(nombre)).get('items', []); break
            except Exception as ex: mal.append(str(ex)[:110])
        if lista is not None: break
    if lista is None: raise OSError('los buscadores de canales no contestan: ' + ' / '.join(dict.fromkeys(mal)))
    k, mejor = norm(nombre), {}
    for x in lista:
        n, m = norm(x.get('name')), re.search(r'/channel/(UC[\w-]{22})', str(x.get('url', '')))
        if not m: continue
        pega = n.replace(' ', '')
        if x.get('verified') and pega in {a + k.replace(' ', '') + b for a in ('', 'the') for b in ('', 'vevo', 'official', 'oficial', 'music', 'tv')}: mejor[m.group(1)] = int(x.get('subscribers') or 0)
        elif n in (k + ' topic', k + ' tema'): mejor.setdefault(m.group(1), -5)            # canal automático con sus discos: solo si no hay otro
    est['canales'][k] = {'id': max(mejor, key=mejor.get) if mejor else '', 't': time.time()}
    return est['canales'][k]['id']
def videos(canal):
    import html
    req = urllib.request.Request('https://www.youtube.com/feeds/videos.xml?channel_id=' + canal, headers={'User-Agent': 'Mozilla/5.0 (casa)'})
    with urllib.request.urlopen(req, timeout=20) as r: x = r.read(600_000).decode('utf-8', 'ignore')
    out = []
    for e in x.split('<entry>')[1:]:
        v, t, f = (re.search(p, e) for p in (r'<yt:videoId>([\w-]{11})<', r'<title>([^<]*)<', r'<published>(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)'))
        if not (v and t and f) or '/shorts/' in e: continue              # los vídeos cortos verticales no
        out.append({'v': v.group(1), 'n': html.unescape(t.group(1))[:140], 'f': calendar.timegm(time.strptime(f.group(1), '%Y-%m-%dT%H:%M:%S'))})
    return out
def youtube(gente, est, log):
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    de, mal = {}, []
    for nombre in {norm(c): c for ap in gente.values() for p in ap.values() if p['k'] for c in p['cantantes']}.values():
        try:
            canal = canal_youtube(nombre, est)
            if canal: de[norm(nombre)] = [dict(v, c=nombre) for v in videos(canal)]; time.sleep(1)
        except Exception as ex: mal.append((nombre, str(ex)[:420]))
    if mal and est.get('ytMal') != mal[0][1]: log('Mi Música, YouTube: no pude mirar a %s (%s)' % (', '.join(n for n, _ in mal), mal[0][1]))
    est['ytMal'] = mal[0][1] if mal else ''
    for yo, ap in gente.items():
        for mid, p in ap.items():
            if not p['k']: continue
            dias, cada, total = (240, 10, 50) if yo in NINOS else (60, 3, 18)      # a los niños van más: la app les quita los que no pasan el filtro
            l = sorted((v for c in dict.fromkeys(norm(c) for c in p['cantantes']) for v in [w for w in de.get(c, []) if time.time() - w['f'] < dias * 86400][:cada]), key=lambda v: -v['f'])[:total]
            t = json.dumps(l, ensure_ascii=False); h = hashlib.sha1((t + p['k']).encode()).hexdigest()
            if not l or est.setdefault('ytDicho', {}).get(mid) == h: continue
            iv = os.urandom(12); dato = base64.b64encode(iv).decode() + '.' + base64.b64encode(AESGCM(base64.b64decode(p['k'])).encrypt(iv, t.encode(), None)).decode()
            _pide(NUBE + 'musica-youtube-%s?updateMask.fieldPaths=%s' % (yo, urllib.parse.quote(mid)), 'PATCH', {'fields': {mid: {'stringValue': dato}}})
            est['ytDicho'][mid] = h; log('Mi Música, YouTube: %d vídeos para %s' % (len(l), yo.title()))
    if mal: est['ytT'] = time.time() - 2 * 3600 + 900           # lo que falló se vuelve a mirar en un cuarto de hora

# ── Memoria ──
def cargar():
    try: return json.load(open(ESTADO, encoding='utf-8'))
    except (OSError, ValueError): return {}
def guardar(est):
    t = ESTADO + '.tmp'
    with open(t, 'w', encoding='utf-8') as f: json.dump(est, f, ensure_ascii=False)
    os.replace(t, ESTADO)

# ── Mandar ──
def mandar(yo, aparatos, titulo, texto, url, etiqueta, log):
    import push
    ok = 0
    for mid, p in list(aparatos.items()):
        c = None
        for intento in (1, 2):
            try: c = push.enviar(p, titulo, texto, url, etiqueta)
            except Exception as ex: c = 'error: %r' % ex
            if isinstance(c, int) and 0 < c < 500: break
            if intento == 1: time.sleep(3)
        if c in (200, 201, 202): ok += 1
        elif c in (404, 410):
            quitar_movil(yo, mid); aparatos.pop(mid, None); log('Mi Música: un móvil de %s ya no recibe avisos, lo quito' % yo.title())
        else: log('Mi Música: aviso no entregado a %s (%s)' % (yo.title(), c))
    return ok

def mensaje(yo, nuevos):
    """nuevos = [(cantante seguido, título, cantante del disco, canciones)]"""
    if len(nuevos) == 1:
        quien, tit, de, n = nuevos[0]
        texto = '«%s»' % tit + (' · ' + de if norm(de) != norm(quien) else '') + (' · %d canciones' % n if n > 3 else '')
        return ('🎵 %s nuev%s de %s' % (('Disco', 'o', quien) if n > 3 else ('Canción', 'a', quien)), texto,
                './index.html?p=%s&buscar=%s' % (yo, urllib.parse.quote(quien + ' ' + re.sub(r'\s*[\(\[].*$', '', tit))))
    return ('🎵 %d novedades de tus cantantes' % len(nuevos), ' · '.join('%s: %s' % (q, t) for q, t, _, _ in nuevos)[:300], './index.html?p=%s&novedades=1' % yo)

def revisar(gente, est, log, solo_recien_seguidos=False):
    """Mira los lanzamientos de todos los cantantes y avisa a cada uno de los suyos. Devuelve False si Apple no contestó.
    Con solo_recien_seguidos apunta lo que ya tienen publicado los cantantes nuevos y no avisa de nada."""
    todos, vistos, fallos, nuevos = {}, est.setdefault('vistos', {}), 0, {}
    for ap in gente.values():
        for p in ap.values():
            for c in p['cantantes']:
                if not (solo_recien_seguidos and norm(c) in vistos): todos.setdefault(norm(c), c)
    for k, nombre in todos.items():
        try:
            aid = id_cantante(nombre, est)
            if not aid: continue
            l = lanzamientos(aid); fallos = 0
        except Exception as ex:
            fallos += 1; log('Mi Música: no pude mirar a %s (%r)' % (nombre, ex))
            if fallos >= 3: return False
            continue
        primera = k not in vistos                                # cantante recién seguido: lo que ya había no es novedad
        ya = vistos.setdefault(k, [])
        feos = {norm(x[1]) for x in l if not x[5]}                # si hay versión explícita, la limpia tampoco va a los niños
        for cid, tit, de, f, n, apto in l:
            if cid in ya: continue
            ya.append(cid)
            if not primera and time.time() - f < DIAS * 86400: nuevos.setdefault(k, []).append((nombre, tit, de, n, apto and norm(tit) not in feos))
        del ya[:-80]
    if solo_recien_seguidos: return True
    for yo, ap in gente.items():
        mios, dicho = [], est.setdefault('dicho', {}).setdefault(yo, [])
        for k in dict.fromkeys(norm(c) for p in ap.values() for c in p['cantantes']):
            for x in nuevos.get(k, []):
                if yo in NINOS and not x[4]: continue
                h = norm(x[1] + ' ' + x[2])                      # el mismo disco sale a veces dos veces (normal y explícito)
                if h not in dicho: dicho.append(h); mios.append(x[:4])
        del dicho[:-200]
        if mios:
            t, x, u = mensaje(yo, mios); log('Mi Música → %s: %s %s' % (yo.title(), t, x))
            if (not hora_buena(yo) or mandar(yo, ap, t, x, u, 'novedades', log) == 0) and ap: est.setdefault('pendiente', {})[yo] = [t, x, u, time.time()]
        if ap: contar_a_la_app(yo, revision=time.time(), nuevos=len(mios))
    return True

def una_vuelta(est, log):
    gente = {}
    for yo in PERSONAS:
        ap = {}
        for mid, c in moviles(yo).items():
            h = hashlib.sha1(c.encode()).hexdigest()[:12]
            if est.setdefault('malos', {}).get(mid) == h: continue
            try: p = leer_movil(yo, c)
            except Exception as ex: p = None; log('Mi Música: no pude leer un móvil de %s (%r)' % (yo.title(), ex))
            if p: ap[mid] = p
            else: est['malos'][mid] = h
        for mid, p in list(ap.items()):                          # ¿ha pedido un aviso de prueba?
            t = int(p.get('prueba') or 0)
            if t and est.setdefault('pruebas', {}).get(mid) != t:
                est['pruebas'][mid] = t
                if time.time() - t / 1000 < 1800:
                    ok = mandar(yo, {mid: p}, '🎵 Mi Música', '¡Funciona! Aquí te llegarán las canciones nuevas de tus cantantes.', './index.html?p=%s&novedades=1' % yo, 'prueba', log)
                    log('Mi Música: aviso de prueba a %s (%s)' % (yo.title(), 'entregado' if ok else 'no salió')); contar_a_la_app(yo, prueba=t, pruebaOk=ok)
        if ap: gente[yo] = ap
        pe = est.get('pendiente', {}).get(yo)                    # una novedad que no salió por falta de internet
        if pe and ap and hora_buena(yo):
            if time.time() - pe[3] > 2 * 86400 or mandar(yo, ap, pe[0], pe[1], pe[2], 'novedades', log): del est['pendiente'][yo]
    if not gente: return
    quien = sorted(m + p['k'] + '|'.join(p['cantantes']) for ap in gente.values() for m, p in ap.items() if p['k'])
    if quien and (time.time() - est.get('ytT', 0) >= 2 * 3600 or est.get('ytQuien') != hashlib.sha1(('2' + repr(quien)).encode()).hexdigest()):
        est['ytT'], est['ytQuien'] = time.time(), hashlib.sha1(('2' + repr(quien)).encode()).hexdigest()
        try: youtube(gente, est, log)
        except Exception as ex: log('Mi Música, YouTube: %r' % ex)
    if time.time() < est.get('espera', 0): return
    # Cantante recién seguido: se apunta enseguida lo que ya tiene publicado, para avisar solo de lo que salga después.
    if any(norm(c) not in est.get('vistos', {}) and est.get('ids', {}).get(norm(c), {}).get('id', 1) for ap in gente.values() for p in ap.values() for c in p['cantantes']):
        bien = revisar(gente, est, log, solo_recien_seguidos=True)
    elif DE <= time.localtime().tm_hour < A and time.time() - est.get('revisado', 0) >= CADA:
        bien = revisar(gente, est, log)
        if bien: est['revisado'] = time.time()
    else: return
    est['espera'] = time.time() + (60 if bien else 3600)         # si Apple no contesta, se deja tranquilo 1 h

def bucle(log):
    time.sleep(20); avisado = ''
    while True:
        est = cargar()
        try: una_vuelta(est, log); avisado = ''
        except Exception as ex:
            t = type(ex).__name__                                # sin internet sale lo mismo cada 2 min: se apunta una vez
            if t != avisado: log('Mi Música, avisos: %r' % ex); avisado = t
        try: guardar(est)
        except OSError as ex: log('Mi Música: no pude guardar la memoria: %r' % ex)
        time.sleep(120)

if __name__ == '__main__' and 'prueba' in sys.argv:
    est = cargar()
    for yo in PERSONAS:
        m = moviles(yo); print(yo, '· móviles con avisos:', len(m))
        for mid, c in m.items():
            p = leer_movil(yo, c); print('  ', mid, '→', (p['endpoint'].split('/')[2] + ' · sigue a: ' + ', '.join(p['cantantes'])) if p else 'no vale')
