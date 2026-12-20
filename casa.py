# Mi Casa — el PC mira la red de casa y lo apunta en la nube familiar (familias/<id>/appdata/mi-casa).
# La app del móvil (index.html, en GitHub Pages) lo enseña. Solo LEE los aparatos: no enciende ni apaga nada.
#   pythonw casa.py        → siempre, cada 2 minutos (una sola copia a la vez)
#   python casa.py una     → una vez, enseña lo que ve y lo sube
#   python casa.py prueba  → una vez, enseña lo que ve y NO sube nada
import concurrent.futures as cf, hashlib, ipaddress, json, os, re, socket, struct, subprocess, sys, threading, time, urllib.parse, urllib.request

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)
import cast

FAM_ARCHIVO = os.path.join(AQUI, '..', '..', 'Familia', '.clave_familiar_id')   # fuera del repositorio
NUBE = 'https://firestore.googleapis.com/v1/projects/familia-diaz-gonzalez/databases/(default)/documents/familias/%s/appdata/mi-casa'
VERSION = '1.8'   # la app la mira para saber si el PC usa ya el programa nuevo
REGISTRO = os.path.join(AQUI, 'casa.log')
OUI = os.path.join(AQUI, 'fabricantes.json')   # prefijo MAC → fabricante (lista pública del IEEE, se baja sola)
ARGS = sys.argv[1:]
VER = 'una' in ARGS or 'prueba' in ARGS

def log(t):
    if VER: print(t)
    try:
        if os.path.getsize(REGISTRO) > 400_000:   # se queda con la mitad más nueva
            datos = open(REGISTRO, encoding='utf-8', errors='ignore').read(); open(REGISTRO, 'w', encoding='utf-8').write(datos[-200_000:])
    except OSError: pass
    try:
        with open(REGISTRO, 'a', encoding='utf-8') as f: f.write(time.strftime('%d/%m %H:%M ') + t + '\n')
    except OSError: pass

# ── Nube (Firestore REST) ──
def _val(v):
    if v is None: return {'nullValue': None}
    if isinstance(v, bool): return {'booleanValue': v}
    if isinstance(v, int): return {'integerValue': str(v)}
    if isinstance(v, float): return {'doubleValue': v}
    if isinstance(v, dict): return {'mapValue': {'fields': {k: _val(x) for k, x in v.items()}}}
    if isinstance(v, (list, tuple)): return {'arrayValue': {'values': [_val(x) for x in v]}}
    return {'stringValue': str(v)}
def nube(metodo='GET', cuerpo=None, mascaras=(), doc='mi-casa'):
    fam = open(FAM_ARCHIVO, encoding='utf-8').read().strip()
    q = '&'.join('updateMask.fieldPaths=' + urllib.parse.quote(m) for m in mascaras)
    req = urllib.request.Request((NUBE % fam).rsplit('/', 1)[0] + '/' + doc + ('?' + q if q else ''), data=json.dumps(cuerpo).encode() if cuerpo is not None else None,
                                 method=metodo, headers={'Content-Type': 'application/json'})
    with urllib.request.urlopen(req, timeout=20) as r: return json.load(r)

# ── Fabricantes ──
def fabricantes():
    try: return json.load(open(OUI, encoding='utf-8'))
    except (OSError, ValueError): pass
    import csv, io
    try:
        txt = urllib.request.urlopen(urllib.request.Request('https://standards-oui.ieee.org/oui/oui.csv', headers={'User-Agent': 'Mozilla/5.0 (casa)'}), timeout=120).read().decode('utf-8', 'ignore')
        d = {r['Assignment']: r['Organization Name'] for r in csv.DictReader(io.StringIO(txt))}
        json.dump(d, open(OUI, 'w', encoding='utf-8')); return d
    except Exception as ex: log('Sin lista de fabricantes: %r' % ex); return {}

# ── Red ──
def mi_red():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        for destino in ('192.168.1.1', '8.8.8.8'):   # la IP del wifi (no la de una VPN)
            s.connect((destino, 80)); ip = s.getsockname()[0]
            if ipaddress.ip_address(ip).is_private and not ip.startswith('10.'): break
    finally: s.close()
    for linea in subprocess.run(['ipconfig'], capture_output=True, text=True, encoding='cp850', errors='ignore').stdout.splitlines():
        m = re.search(r'IPv4.*?:\s*(192\.168\.\d+\.\d+)', linea)
        if m: ip = m.group(1); break
    return ipaddress.ip_network(ip + '/24', strict=False), ip

def tabla_arp(red):
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        for _ in range(2):
            for ip in red.hosts():
                try: s.sendto(b'\0', (str(ip), 9))
                except OSError: pass
            time.sleep(1.5)
    finally: s.close()
    salida = subprocess.run(['arp', '-a'], capture_output=True, text=True, encoding='cp850', errors='ignore', creationflags=0x08000000).stdout
    return {ip: mac.upper().replace('-', ':') for ip, mac in re.findall(r'(\d+\.\d+\.\d+\.\d+)\s+([0-9a-f-]{17})\s+din', salida, re.I)
            if ipaddress.ip_address(ip) in red}

PUERTOS = [80, 631, 6668, 8008, 8009, 4070, 18088, 9100]
def abiertos(ip):
    r = []
    for p in PUERTOS:
        try:
            with socket.create_connection((ip, p), 0.5): r.append(p)
        except OSError: pass
    return r

def preguntar_router(ip, router):
    """El nombre que el aparato le dio al router (DNS inverso a mano: Windows descarta los que llevan paréntesis, como la cerradura)."""
    nom = b''.join(bytes([len(x)]) + x.encode() for x in ip.split('.')[::-1] + ['in-addr', 'arpa']) + b'\0'
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.settimeout(1.5)
        s.sendto(b'\x00\x07\x01\x00\x00\x01\x00\x00\x00\x00\x00\x00' + nom + b'\x00\x0c\x00\x01', (router, 53)); r = s.recv(1024)
    if r[:2] != b'\x00\x07' or r[6:8] == b'\0\0': return ''
    i = 12 + len(nom) + 4
    if r[i] >= 192: i += 2
    else: i = r.index(b'\0', i) + 1
    i += 10
    if r[i] >= 192: i = (r[i] & 63) << 8 | r[i + 1]
    return r[i + 1:i + 1 + r[i]].decode('utf-8', 'replace')

def nombre_red(ip, router=None):
    n = ''
    try: n = socket.gethostbyaddr(ip)[0].split('.')[0]
    except OSError: pass
    if not n and router:
        try: n = preguntar_router(ip, router)
        except (OSError, IndexError, ValueError): pass
    return re.sub(r'[^\w .-]+', ' ', n).strip()[:40]

def clasificar(ip, mac, fab, host, pts, router):
    """(tipo, icono, nombre sugerido)"""
    f, h = fab.lower(), host.lower()
    if ip == router: return 'red', '📶', 'Router wifi'
    if 18088 in pts: return '3d', '🧊', 'Impresora 3D Anycubic'
    if 'cuco-plug' in h or 'plug' in h: return 'enchufe', '🔌', 'Enchufe Xiaomi'
    if 'camera' in h or 'chuangmi' in h or 'imilab' in f: return 'camara', '📷', 'Cámara Xiaomi'
    if 'ezviz' in h and h.startswith('a3'): return 'cerradura', '🚪', 'Cerradura de la puerta'   # A3 = la cajita wifi de la cerradura DL01
    if 'ezviz' in f: return 'camara', '📷', 'Cámara Ezviz'
    if 'hp inc' in f or 'hewlett' in f or (631 in pts and 9100 in pts): return 'impresora', '🖨️', 'Impresora HP'
    if 8009 in pts and 'google' in f: return 'tele', '📺', 'Chromecast'
    if 8009 in pts: return 'tele', '📺', 'Tele'
    if 'amazon' in f: return 'altavoz', '🗣️', 'Alexa'
    if 6668 in pts: return 'enchufe', '💡', 'Aparato Tuya (enchufe o luz)'
    if 'espressif' in f: return 'inteligente', '💡', 'Aparato inteligente'
    if 'sony interactive' in f: return 'consola', '🎮', 'PlayStation'
    if 'nintendo' in f: return 'consola', '🎮', 'Nintendo Switch'
    if 'xiaomi' in f and 80 in pts: return 'red', '📶', 'Repetidor wifi Xiaomi'
    if int(mac.split(':')[0], 16) & 2 or 'iphone' in h or 'ipad' in h:   # el nombre que da el propio aparato, si lo da
        if 'ipad' in h: return 'movil', '📱', 'iPad'
        if 'iphone' in h: return 'movil', '📱', 'iPhone'
        return 'movil', '📱', host if re.search('[a-z]{3}', h) else 'Móvil, tablet u ordenador'
    if 'xiaomi' in f: return 'inteligente', '💡', 'Aparato Xiaomi'
    return 'otro', '❔', fab.split(',')[0][:30] or 'Aparato desconocido'

# ── Impresora de papel (IPP): estado y tóner ──
def ipp(ip):
    def at(tag, n, v): n, v = n.encode(), v.encode(); return bytes([tag]) + struct.pack('!H', len(n)) + n + struct.pack('!H', len(v)) + v
    cuerpo = b'\x01\x01' + struct.pack('!HI', 0x000B, 1) + b'\x01' + at(0x47, 'attributes-charset', 'utf-8') + at(0x48, 'attributes-natural-language', 'es') + at(0x45, 'printer-uri', 'ipp://%s/ipp/print' % ip) + b'\x03'
    r = urllib.request.urlopen(urllib.request.Request('http://%s:631/ipp/print' % ip, data=cuerpo, headers={'Content-Type': 'application/ipp'}), timeout=8).read()
    i, out, ult = 8, {}, None
    while i < len(r):
        t = r[i]; i += 1
        if t < 0x10:
            if t == 3: break
            continue
        nl = struct.unpack('!H', r[i:i + 2])[0]; i += 2; n = r[i:i + nl].decode('utf-8', 'ignore'); i += nl
        vl = struct.unpack('!H', r[i:i + 2])[0]; i += 2; v = r[i:i + vl]; i += vl
        if n: ult = n
        out.setdefault(ult, []).append(struct.unpack('!i', v)[0] if t in (0x21, 0x23) and vl == 4 else v.decode('utf-8', 'ignore'))
    COL = {'black': 'Negro', 'cyan': 'Cian', 'magenta': 'Magenta', 'yellow': 'Amarillo'}
    toner = [{'color': COL.get(n.split()[0], n), 'hex': c, 'nivel': l} for n, l, c in zip(out.get('marker-names', []), out.get('marker-levels', []), out.get('marker-colors', []))]
    est = {3: 'lista', 4: 'imprimiendo', 5: 'parada'}.get((out.get('printer-state') or [0])[0], '')
    avisos = [a for a in out.get('printer-state-reasons', []) if a and a != 'none']
    return {'modelo': (out.get('printer-make-and-model') or [''])[0], 'estado': est, 'toner': toner, 'avisos': avisos}

# ── Una vuelta ──
def mac_id(mac): return hashlib.sha1(mac.encode()).hexdigest()[:10]

def vuelta(previos):
    t0 = time.time()
    red, yo = mi_red(); router = str(next(red.hosts()))
    fab = fabricantes(); arp = tabla_arp(red)
    arp.pop(yo, None)
    with cf.ThreadPoolExecutor(32) as ex:
        pts = dict(zip(arp, ex.map(abiertos, arp)))
        hosts = dict(zip(arp, ex.map(lambda ip: nombre_red(ip, router), arp)))
    ahora = time.strftime('%Y-%m-%dT%H:%M:%S')
    aparatos = {}
    for ip, mac in arp.items():
        f = fab.get(mac.replace(':', '')[:6], '')
        tipo, ico, nombre = clasificar(ip, mac, f, hosts[ip], pts[ip], router)
        a = {'ip': ip, 'tipo': tipo, 'icono': ico, 'sugerido': nombre, 'fabricante': f[:40], 'red': hosts[ip], 'encendido': True, 'visto': ahora}
        if tipo == 'tele':
            st = cast.estado(ip)
            if st is not None: a['tele'] = st
            try:   # el nombre que tiene puesto en Google Home («Dormitorio principal»…)
                n = json.load(urllib.request.urlopen('http://%s:8008/setup/eureka_info?params=name' % ip, timeout=3)).get('name')
                if n: a['sugerido'] = ('Chromecast · ' if 'google' in f.lower() else 'Tele · ') + n
            except Exception: pass
        if tipo == 'impresora':
            try: a['papel'] = ipp(ip)
            except Exception as ex: log('HP sin respuesta: %r' % ex)
        aparatos[mac_id(mac)] = a
    # Los que no se ven ahora siguen en la lista como apagados (la red «olvida» a los que duermen)
    for k, a in (previos or {}).items():
        if k not in aparatos and isinstance(a, dict):
            aparatos[k] = dict(a, encendido=False)
            for x in ('tele', 'papel'): aparatos[k].pop(x, None)
    # Internet
    internet = -1
    for destino in ('8.8.8.8', '1.1.1.1'):   # dos sitios distintos: que uno no conteste no es un corte
        t = time.time()
        try: socket.create_connection((destino, 53), 3).close(); internet = round((time.time() - t) * 1000); break
        except OSError: pass
    return {'aparatos': aparatos, 'pc': {'visto': ahora, 'internetMs': internet, 'tarda': round(time.time() - t0), 'version': VERSION}}

def py(v):
    if 'mapValue' in v: return {k: py(x) for k, x in v['mapValue'].get('fields', {}).items()}
    if 'arrayValue' in v: return [py(x) for x in v['arrayValue'].get('values', [])]
    for k in ('stringValue', 'booleanValue', 'doubleValue'):
        if k in v: return v[k]
    if 'integerValue' in v: return int(v['integerValue'])
    return None
def leer(*campos):
    """Documento de la nube (solo los campos pedidos, si se dan)."""
    fam = open(FAM_ARCHIVO, encoding='utf-8').read().strip()
    q = '&'.join('mask.fieldPaths=' + c for c in campos)
    with urllib.request.urlopen(NUBE % fam + ('?' + q if q else ''), timeout=20) as r: d = json.load(r)
    return {k: py(v) for k, v in d.get('fields', {}).items()}
def leer_previos():
    try: return leer('aparatos').get('aparatos') or {}
    except Exception: return {}

# ── Memoria local (qué avisos ya se mandaron) ──
ESTADO = os.path.join(AQUI, 'estado_local.json')
def cargar_estado():
    try: return json.load(open(ESTADO, encoding='utf-8'))
    except (OSError, ValueError): return {}
def guardar_estado(e): json.dump(e, open(ESTADO, 'w', encoding='utf-8'), ensure_ascii=False)

# ── Estadísticas (19/12/2026): minutos de cada aparato por día, en el documento «mi-casa-datos» ──
# Los móviles NO se cuentan a propósito: dirían quién está en casa, y eso lo tiene que decidir la familia.
DATOS = os.path.join(AQUI, 'estadisticas.json')   # fuera de git
CUENTA, CERROJO = {}, threading.Lock()
def contar(que):
    with CERROJO: CUENTA[que] = CUENTA.get(que, 0) + 1
def cargar_datos():
    try: return json.load(open(DATOS, encoding='utf-8'))
    except (OSError, ValueError): return {'dias': {}}
def sumar(d, k, n): d[k] = round(d.get(k, 0) + n, 1)
def estadisticas(d, est, datos):
    """Suma esta vuelta al día de hoy. Solo se sabe lo que pasa con el PC encendido."""
    ahora = time.time(); paso = (ahora - float(est.get('datosT') or 0)) / 60; est['datosT'] = ahora
    if not 0 < paso <= 6: paso = 2   # primera vuelta o PC recién despierto
    dia = datos['dias'].setdefault(time.strftime('%Y-%m-%d'), {})
    sumar(dia, 'pc', paso)
    ms = d['pc']['internetMs']
    if ms >= 0: sumar(dia, 'netOk', paso); sumar(dia, 'netMs', ms); sumar(dia, 'netN', 1)
    else: sumar(dia, 'netNo', paso)
    for k, a in d['aparatos'].items():
        if a.get('tipo') == 'movil' or not a.get('encendido'): continue
        sumar(dia.setdefault('on', {}), k, paso)
        app = (a.get('tele') or {}).get('app')
        if app: sumar(dia.setdefault('ve', {}), k, paso); sumar(dia.setdefault('apps', {}), app[:40], paso)
    with CERROJO: cuenta = dict(CUENTA); CUENTA.clear()
    for k, n in cuenta.items(): sumar(dia, k, n)
    for v in sorted(datos['dias'])[:-60]: del datos['dias'][v]
    tmp = DATOS + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f: json.dump(datos, f, ensure_ascii=False)
    os.replace(tmp, DATOS)   # si se apaga a mitad de escribir, no se pierde lo anterior
    if ahora - float(est.get('datosSubida') or 0) >= 600:   # a la nube cada 10 min, para no gastar cupo
        nube('PATCH', {'fields': {'dias': _val(datos['dias']), 'visto': _val(time.strftime('%Y-%m-%dT%H:%M:%S'))}}, ('dias', 'visto'), doc='mi-casa-datos')
        est['datosSubida'] = ahora

# ── Notificaciones ──
# Cada móvil elige en la app qué avisos no quiere (suscripciones.<sid>.no) y sus horas de silencio (silencio {de, a})
CATEGORIAS = [('Cámara', 'camara'), ('Cerradura', 'camara'), ('Internet', 'internet'), ('Poco tóner', 'toner'), ('Impresora 3D', '3d'),
              ('Tareas', 'tareas'), ('Resumen', 'resumen'), ('Aparato', 'nuevo')]
def categoria(titulo): return next((c for p, c in CATEGORIAS if p in titulo), '')
def en_silencio(sub, hora=None):
    s = sub.get('silencio') or {}
    try: de, a = int(s['de']), int(s['a'])
    except (KeyError, TypeError, ValueError): return False
    h = time.localtime().tm_hour if hora is None else hora
    return de != a and (de <= h < a if de < a else h >= de or h < a)
def soltar_guardados(doc, est):
    """Lo que llegó en las horas de silencio sale junto al terminar."""
    subs, g = doc.get('suscripciones') or {}, est.get('guardados') or {}
    if not subs: return   # sin nube no se sabe: esperar
    for sid in list(g):
        if sid not in subs: del g[sid]; continue
        if en_silencio(subs[sid]): continue
        l = g.pop(sid)
        if len(l) == 1: avisar(doc, l[0][0], l[0][1], l[0][2], solo=sid)
        elif l: avisar(doc, '🌙 %d avisos mientras no molestaba' % len(l), ' · '.join(x[1] for x in l)[:400], './#avisos', solo=sid)

def avisar(doc, titulo, texto, url='./', etiqueta=None, solo=None, est=None):
    """Manda la notificación a todos los móviles apuntados (o solo a uno). Borra los que ya no existen."""
    try: import push
    except Exception as ex: log('Sin notificaciones: %r' % ex); return 0
    subs = doc.get('suscripciones') or {}
    ok = 0
    for sid, sub in subs.items():
        if solo and sid != solo: continue
        if not solo:
            if categoria(titulo) in (sub.get('no') or []): continue
            if est is not None and en_silencio(sub):
                l = est.setdefault('guardados', {}).setdefault(sid, []); l.append([titulo, texto, url]); del l[:-20]; continue
        c = None
        for intento in (1, 2):   # un móvil con datos raros no debe parar los avisos de los demás
            try: c = push.enviar(sub, titulo, texto, url, etiqueta)
            except Exception as ex: c = 'error: %r' % ex
            if isinstance(c, int) and c < 500 and c != 0: break
            if intento == 1: time.sleep(3)
        contar('avisosOk' if c in (200, 201, 202) else 'avisosNo')
        if c in (200, 201, 202): ok += 1
        elif c in (404, 410):
            try: nube('PATCH', {'fields': {}}, ('suscripciones.' + sid,)); log('Móvil dado de baja de los avisos: ' + sub.get('nombre', sid))
            except Exception as ex: log('No pude dar de baja un móvil: %r' % ex)
        else: log('Aviso no entregado (%s) a %s' % (c, sub.get('nombre', sid)))
    return ok

CAM_VUELTAS = 5   # unos 10 min sin verse. Con 2 vueltas casi todo eran falsas alarmas (19/12/2026)
IMP3D = 'https://elguaro433.github.io/impresora-3d/'
def nombre(doc, k, a):
    n = (doc.get('nombres') or {}).get(k) or {}
    base = a.get('sugerido', 'Aparato')
    if base.startswith('Móvil, tablet'): base = 'Aparato'
    return n.get('nombre') or (base + ' de ' + n['dueno'] if n.get('dueno') else a.get('sugerido', 'Aparato'))

def revisar_eventos(d, doc, est):
    """Compara con la vuelta anterior y devuelve los eventos nuevos [(icono, texto, titulo_push, url)]."""
    ev, A = [], d['aparatos']
    ahora = time.strftime('%Y-%m-%dT%H:%M:%S')
    # Aparatos nuevos en el wifi
    conocidos = set(est.get('conocidos') or [])
    if conocidos:
        for k, a in A.items():
            if k not in conocidos and a.get('encendido'):
                est.setdefault('nuevos', {})[k] = ahora
                if a.get('tipo') == 'movil': t = 'Se conectó un móvil, tablet u ordenador nuevo (%s). Abre Mi Casa y di si es vuestro.' % a['ip']
                else: t = 'Se conectó un aparato nuevo al wifi: %s (%s, %s). Abre Mi Casa y di si es vuestro.' % (a['sugerido'], a.get('fabricante') or 'fabricante desconocido', a['ip'])
                ev.append(('🆕', t, 'Aparato nuevo en el wifi', './'))
    est['conocidos'] = sorted(conocidos | set(A))
    # «nuevo» se queda puesto hasta que en la app digan «Es nuestro» o «No lo conozco» (nombres.<id>.conf), o le pongan nombre
    nuevos, nom = est.setdefault('nuevos', {}), doc.get('nombres') or {}
    for k in list(nuevos):
        n = nom.get(k) or {}
        if k not in A or n.get('conf') or n.get('nombre') or n.get('dueno') or n.get('oculto'): del nuevos[k]
    for k, a in A.items():
        a.pop('nuevo', None)
        if k in nuevos: a['nuevo'] = nuevos[k]
    # Los marcados «No lo conozco»: avisar cada vez que vuelven después de más de una hora fuera
    ajenos = est.setdefault('ajenos', {})
    for k in [k for k in ajenos if (nom.get(k) or {}).get('conf') != 'ajeno']: del ajenos[k]
    for k, a in A.items():
        if (nom.get(k) or {}).get('conf') != 'ajeno' or not a.get('encendido'): continue
        if k in ajenos and time.time() - ajenos[k] > 3600: ev.append(('⚠️', 'Ha vuelto al wifi un aparato que marcasteis como desconocido: %s (%s).' % (a['sugerido'], a['ip']), 'Aparato desconocido', './'))
        ajenos[k] = time.time()
    # Al encender el PC (o al despertar) el wifi aún no contesta bien: las primeras vueltas no cuentan como caída,
    # y un corte de internet a medias no se apunta (lo que estuvo parado fue el PC, no internet)
    if time.time() - float(est.get('ultimaVuelta') or 0) > 600: est['gracia'] = 3; est.pop('corte', None)
    est['ultimaVuelta'] = time.time()
    gracia = est.get('gracia') or 0
    if gracia: est['gracia'] = gracia - 1
    # Cámaras: avisar si llevan CAM_VUELTAS sin verse, y cuando vuelven
    caidas = est.setdefault('camaras', {})
    for k, a in A.items():
        if a.get('tipo') not in ('camara', 'cerradura'): continue
        n = nombre(doc, k, a)
        ico, que = ('🚪', 'Cerradura') if a['tipo'] == 'cerradura' else ('📷', 'Cámara')
        if not a.get('encendido'):
            if not gracia: caidas[k] = caidas.get(k, 0) + 1
            a['caida'] = caidas.get(k, 0) >= CAM_VUELTAS
            if caidas.get(k) == CAM_VUELTAS and not gracia: ev.append((ico, '%s se ha desconectado.' % n, que + ' desconectada', './'))
        else:
            a['caida'] = False
            if caidas.get(k, 0) >= CAM_VUELTAS: ev.append((ico, '%s vuelve a funcionar.' % n, que + ' conectada otra vez', './'))
            caidas[k] = 0
    # Internet: apuntar cortes y avisar cuando vuelve
    ms = d['pc']['internetMs']
    if ms < 0 and not est.get('corte'): est['corte'] = ahora
    elif ms >= 0 and est.get('corte'):
        desde = est.pop('corte'); mins = max(1, round((time.time() - time.mktime(time.strptime(desde, '%Y-%m-%dT%H:%M:%S'))) / 60))
        est.setdefault('cortes', []).append({'desde': desde, 'hasta': ahora, 'min': mins}); est['cortes'] = est['cortes'][-40:]
        d['internet'] = {'cortes': est['cortes']}
        ev.append(('🌐', 'Internet ha vuelto. Estuvo caído %d min.' % mins, 'Internet ha vuelto', './'))
    elif est.get('cortes') and not (doc.get('internet') or {}).get('cortes'): d['internet'] = {'cortes': est['cortes']}
    # Tóner: avisar una vez por color al bajar del 15 %
    ton = est.setdefault('toner', {})
    for k, a in A.items():
        for t in ((a.get('papel') or {}).get('toner') or []):
            c = k + t['color']
            if 0 <= t['nivel'] <= 15 and not ton.get(c): ton[c] = 1; ev.append(('🖨️', 'Queda poco tóner %s (%d %%) en %s.' % (t['color'].lower(), t['nivel'], nombre(doc, k, a)), 'Poco tóner', './'))
            elif t['nivel'] > 25: ton.pop(c, None)
    # Impresora 3D: cuando debería haber terminado un envío (hora de Slicer Next)
    try:
        imp = leer_otro('impresora-3d', 'impresiones', 'envivo')
        hechos = set(est.get('avisos3d') or [])
        for p in (imp.get('impresiones') or {}).values():
            if p.get('ok') or not p.get('inicio') or p['id'] in hechos: continue
            fin = time.mktime(time.strptime(p['inicio'], '%Y-%m-%dT%H:%M')) + float(p.get('horas') or 0) * 3600
            if fin <= time.time() < fin + 12 * 3600:   # 12 h: si acabó de noche con el PC apagado, avisa por la mañana
                hechos.add(p['id']); ev.append(('🧊', 'La impresora 3D debería haber terminado: %s. ¿Qué tal salió?' % p.get('nombre', ''), 'Impresora 3D terminada', IMP3D))
            elif time.time() >= fin + 12 * 3600: hechos.add(p['id'])   # antiguas: no avisar
        est['avisos3d'] = sorted(hechos)[-200:]
    except Exception as ex: log('Sin datos de la impresora 3D: %r' % ex)
    return ev

def leer_otro(doc, *campos):
    fam = open(FAM_ARCHIVO, encoding='utf-8').read().strip()
    url = (NUBE % fam).rsplit('/', 1)[0] + '/' + doc + '?' + '&'.join('mask.fieldPaths=' + c for c in campos)
    with urllib.request.urlopen(url, timeout=20) as r: return {k: py(v) for k, v in json.load(r).get('fields', {}).items()}

def tareas_de_hoy(doc, est):
    """Una vez al día, desde las 9:00: recordar las tareas de casa que tocan."""
    hoy = time.strftime('%Y-%m-%d')
    if est.get('tareasDia') == hoy or time.localtime().tm_hour < 9: return []
    est['tareasDia'] = hoy
    tocan = []
    for t in (doc.get('tareas') or {}).values():
        if not isinstance(t, dict) or not t.get('texto'): continue
        cada = int(t.get('cada') or 0)
        if not t.get('ultima'): tocan.append(t['texto']); continue
        if cada and time.time() >= time.mktime(time.strptime(t['ultima'], '%Y-%m-%d')) + cada * 86400: tocan.append(t['texto'])
    if not tocan: return []
    return [('📋', 'Hoy toca: ' + ', '.join(tocan), 'Tareas de casa', './#tareas')]

def subir(d, eventos_nuevos=(), doc=None):
    campos = {'aparatos': _val(d['aparatos']), 'pc': _val(d['pc'])}; masc = ['aparatos', 'pc']
    if 'internet' in d: campos['internet'] = _val(d['internet']); masc.append('internet')
    if 'resumen' in d: campos['resumen'] = _val(d['resumen']); masc.append('resumen')
    if 'velocidad' in d: campos['velocidad'] = _val(d['velocidad']); masc.append('velocidad')
    if eventos_nuevos:
        lista = ((doc or {}).get('eventos') or []) + [{'t': time.strftime('%Y-%m-%dT%H:%M:%S'), 'ico': i, 'texto': t} for i, t, _, _ in eventos_nuevos]
        campos['eventos'] = _val(lista[-60:]); masc.append('eventos')
    nube('PATCH', {'fields': campos}, masc)

# ── Resumen de la semana: domingos desde las 19:00 (o hasta 3 días después, si el PC estaba apagado) ──
def duracion(m): return '%d min' % m if m < 60 else ('%.1f h' % (m / 60)).replace('.', ',').replace(',0 h', ' h')
def resumen_semanal(d, doc, est, datos, ahora=None):
    from datetime import datetime, timedelta
    ahora = ahora or datetime.now()
    dom = (ahora - timedelta(days=(ahora.weekday() + 1) % 7)).replace(hour=19, minute=0, second=0, microsecond=0)
    if ahora < dom: dom -= timedelta(days=7)
    clave = dom.strftime('%Y-%m-%d')
    if est.get('resumen') == clave or ahora - dom > timedelta(days=3): return []
    est['resumen'] = clave
    claves = [(dom - timedelta(days=i)).strftime('%Y-%m-%d') for i in range(6, -1, -1)]
    dias = [datos['dias'][x] for x in claves if x in datos['dias']]
    if not dias: return []
    def junta(campo):
        t = {}
        for x in dias:
            for k, n in (x.get(campo) or {}).items(): t[k] = t.get(k, 0) + n
        return t
    A, pc, on, ve, apps = d['aparatos'], sum(x.get('pc', 0) for x in dias), junta('on'), junta('ve'), junta('apps')
    cortes = [c for c in est.get('cortes') or [] if claves[0] <= c['desde'][:10] <= clave]
    L = ['🌐 Internet: ' + ('%d corte%s, %d min en total' % (len(cortes), 's' * (len(cortes) > 1), sum(c['min'] for c in cortes)) if cortes else 'sin cortes')]
    if ve: L.append('📺 Tele: ' + duracion(sum(ve.values())) + (' · lo más visto: ' + max(apps, key=apps.get) if apps else ''))
    mal = []
    for k, a in A.items():
        if a.get('tipo') in ('camara', 'cerradura') and k in on and pc > 60:
            p = min(100, on[k] / pc * 100)
            if p < 95: mal.append('%s (conectada el %d %% del tiempo)' % (nombre(doc, k, a), p))
    L.append('⚠️ Han fallado: ' + ', '.join(mal) if mal else '📷 Cámaras y puerta: bien')
    for k, a in A.items():
        for t in (a.get('papel') or {}).get('toner') or []:
            if 0 <= t['nivel'] <= 20: L.append('🖨️ Poco tóner %s: %d %%' % (t['color'].lower(), t['nivel']))
    no = sum(x.get('avisosNo', 0) for x in dias)
    if no: L.append('🔔 Avisos sin entregar: %d' % no)
    L.append('🖥️ PC encendido: %s en %d día%s' % (duracion(pc), len(dias), 's' * (len(dias) > 1)))
    d['resumen'] = {'desde': claves[0], 'hasta': clave, 't': ahora.strftime('%Y-%m-%dT%H:%M:%S'), 'lineas': L}
    return [('🗓️', ' · '.join(L), 'Resumen de la semana', './#datos')]

# ── «Este móvil es mío» ──
# El navegador del móvil se anuncia en el wifi con un nombre al azar (xxxx.local, el que usa WebRTC para no enseñar su IP).
# El móvil nos dice ese nombre por la nube y aquí se pregunta a los aparatos del wifi quién lo tiene.
def pregunta_mdns(ip, host):
    nom = b''.join(bytes([len(x)]) + x.encode() for x in host.split('.')) + b'\0'
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.settimeout(1.2)
        for _ in (1, 2):
            s.sendto(b'\0\x09\0\0\0\x01\0\0\0\0\0\0' + nom + b'\0\x01\x80\x01', (ip, 5353))
            try: r, (de, _p) = s.recvfrom(2048)
            except OSError: continue
            if r[6:8] != b'\0\0' and nom[:-1].lower() in r.lower(): return de
    return None
def buscar_movil(host, aparatos):
    """id del aparato que tiene ese nombre, o None."""
    vivos = {a['ip']: k for k, a in aparatos.items() if a.get('encendido') and a.get('ip')}
    if re.fullmatch(r'192\.168\.\d+\.\d+', host): return vivos.get(host)
    if not re.fullmatch(r'[0-9a-f-]{36}\.local', host): return None
    with cf.ThreadPoolExecutor(32) as ex:
        for ip in ex.map(lambda i: pregunta_mdns(i, host), vivos):
            if ip in vivos: return vivos[ip]
    try: return vivos.get(socket.gethostbyname(host))   # Windows también sabe preguntar por los .local
    except OSError: return None

# ── Órdenes desde el móvil (teles, probar avisos, «este móvil es mío») ──
def atender_ordenes(previos):
    try: ords = leer('ordenes').get('ordenes') or {}
    except Exception: return
    from datetime import datetime, timezone
    for oid, o in sorted(ords.items()):
        res = ''
        try:
            try: edad = (datetime.now(timezone.utc) - datetime.fromisoformat(str(o.get('t')).replace('Z', '+00:00'))).total_seconds()
            except ValueError: edad = 0
            if edad > 120: res = 'no se hizo: llegó tarde (el PC estaba apagado o dormido)'
            elif o.get('accion') == 'probar':
                n = avisar(leer('suscripciones'), '🏠 Mi Casa', 'Los avisos funcionan en este móvil ✅', './', 'prueba', solo=o.get('sub'))
                res = 'aviso de prueba enviado' if n else 'no se pudo entregar el aviso'
            elif o.get('accion') == 'soy':
                quien = re.sub(r'\s+', ' ', str(o.get('dueno') or '')).strip()[:40]
                k = buscar_movil(str(o.get('host') or '').lower(), dict(previos or {})) if quien else None
                if k:
                    nube('PATCH', {'fields': {'nombres': _val({k: {'dueno': quien, 'conf': 'nuestro'}})}}, ('nombres.`%s`.dueno' % k, 'nombres.`%s`.conf' % k))
                    res = 'listo: este móvil es de ' + quien
                else: res = 'no encuentro este móvil en el wifi de casa'
            else:
                a = (previos or {}).get(o.get('aparato')) or {}
                if a.get('tipo') == 'tele' and a.get('ip'):
                    res = cast.ordenar(a['ip'], o['accion'], o.get('valor'))
                    st = cast.estado(a['ip'])
                    if st is not None:
                        a['tele'] = st
                        nube('PATCH', {'fields': {'aparatos': _val({o['aparato']: a})}}, ('aparatos.`%s`' % o['aparato'],))   # con comillas: si el id empieza por número, Firestore lo rechaza sin ellas
                else: res = 'ese aparato no se puede manejar'
        except Exception as ex: res = 'no se pudo: %s' % ex
        contar('ordenesNo' if res.startswith(('no ', 'ese ')) else 'ordenesOk')
        log('Orden %s: %s → %s' % (o.get('accion'), o.get('aparato', ''), res.split(':')[0] if o.get('accion') == 'soy' else res))
        try: nube('PATCH', {'fields': {'ultimaOrden': _val({'id': oid, 'texto': res, 't': time.strftime('%Y-%m-%dT%H:%M:%S')})}}, ('ordenes.' + oid, 'ultimaOrden'))
        except Exception as ex: log('No pude responder a la orden: %r' % ex)

# ── Una vez al día: velocidad de internet ──
UA = {'User-Agent': 'Mozilla/5.0 (casa)'}
def medir_velocidad():
    t = time.time(); urllib.request.urlopen(urllib.request.Request('https://speed.cloudflare.com/__down?bytes=0', headers=UA), timeout=15).read(); ping = (time.time() - t) * 1000
    t = time.time(); n = len(urllib.request.urlopen(urllib.request.Request('https://speed.cloudflare.com/__down?bytes=50000000', headers=UA), timeout=120).read()); baja = n * 8 / (time.time() - t) / 1e6
    datos = os.urandom(10_000_000)
    t = time.time(); urllib.request.urlopen(urllib.request.Request('https://speed.cloudflare.com/__up', data=datos, headers=UA), timeout=120).read(); sube = len(datos) * 8 / (time.time() - t) / 1e6
    return {'t': time.strftime('%Y-%m-%dT%H:%M:%S'), 'bajada': round(baja), 'subida': round(sube), 'ping': round(ping)}

def velocidad_del_dia(doc, est):
    hoy = time.strftime('%Y-%m-%d')
    if est.get('velocidadDia') == hoy or time.localtime().tm_hour < 10: return None
    est['velocidadDia'] = hoy
    try: v = medir_velocidad()
    except Exception as ex: log('Velocidad sin medir: %r' % ex); return None
    log('Velocidad: %(bajada)s Mbps bajada, %(subida)s subida, %(ping)s ms' % v)
    return ((doc.get('velocidad') or []) + [v])[-90:]

# ── Una vez a la semana: copia de seguridad de las apps familiares en el PC ──
COPIAS = os.path.join(AQUI, '..', '..', 'Familia', 'copias_nube')   # fuera de cualquier repositorio
def copia_semanal(est):
    if time.time() - float(est.get('copiaT') or 0) < 7 * 86400: return
    try:
        fam = open(FAM_ARCHIVO, encoding='utf-8').read().strip()
        base = (NUBE % fam).rsplit('/', 1)[0]
        lista = json.load(urllib.request.urlopen(base + '?pageSize=100&mask.fieldPaths=x', timeout=30)).get('documents', [])
        nombres = [d['name'].rsplit('/', 1)[1] for d in lista if not d['name'].rsplit('/', 1)[1].startswith('backup-')]
        carpeta = os.path.join(COPIAS, time.strftime('%Y-%m-%d'))
        os.makedirs(carpeta, exist_ok=True)
        for n in nombres:
            d = json.load(urllib.request.urlopen(base + '/' + n, timeout=60))
            json.dump({k: py(v) for k, v in d.get('fields', {}).items()}, open(os.path.join(carpeta, n + '.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
        viejas = sorted(x for x in os.listdir(COPIAS) if re.match(r'\d{4}-\d{2}-\d{2}$', x))[:-12]   # se quedan las 12 últimas (3 meses)
        import shutil
        for v in viejas: shutil.rmtree(os.path.join(COPIAS, v), ignore_errors=True)
        est['copiaT'] = time.time(); est['copiaUltima'] = time.strftime('%Y-%m-%dT%H:%M:%S')
        log('Copia de seguridad: %d apps en %s' % (len(nombres), carpeta))
    except Exception as ex: log('Copia de seguridad fallida: %r' % ex)

def completar(aparatos, doc):
    """Añade los aparatos que estaban en la nube y no se ven (si el PC arrancó sin wifi se perdían de la lista),
    y quita los móviles y desconocidos sin nombre que llevan más de 30 días sin aparecer."""
    for k, a in (doc.get('aparatos') or {}).items():
        if k not in aparatos and isinstance(a, dict): aparatos[k] = {x: y for x, y in dict(a, encendido=False).items() if x not in ('tele', 'papel')}
    limite, nombres = time.strftime('%Y-%m-%dT%H:%M:%S', time.localtime(time.time() - 30 * 86400)), doc.get('nombres') or {}
    for k in [k for k, a in aparatos.items() if not a.get('encendido') and a.get('tipo') in ('movil', 'otro') and not (nombres.get(k) or {}).get('nombre') and not (nombres.get(k) or {}).get('dueno') and (a.get('visto') or '9') < limite]: del aparatos[k]

ULTIMO_DOC = {}
DATOS_HOY = cargar_datos()
def una_vuelta(previos, est):
    global ULTIMO_DOC
    d = vuelta(previos)
    try: doc = ULTIMO_DOC = leer()
    except Exception: doc = ULTIMO_DOC   # sin internet: se sigue mirando la casa y se apunta el corte
    completar(d['aparatos'], doc)
    ev = revisar_eventos(d, doc, est) + tareas_de_hoy(doc, est)
    try: ev += resumen_semanal(d, doc, est, DATOS_HOY)
    except Exception as ex: log('Resumen de la semana: %r' % ex)
    vel = velocidad_del_dia(doc, est)
    if vel: d['velocidad'] = vel
    copia_semanal(est)
    if est.get('copiaUltima'): d['pc']['copia'] = est['copiaUltima']
    pend = [tuple(x) for x in est.get('pendientes') or []] + ev   # avisos que no salieron por falta de internet
    try:
        subir(d, pend, doc)
        est['pendientes'] = []
    except Exception as ex:
        est['pendientes'] = [list(x) for x in pend][-20:]
        log('Sin nube ahora (%s): %d aviso(s) guardados para luego' % (type(ex).__name__, len(pend)))
        pend = []
    for ico, texto, titulo, url in pend:
        log('Aviso: ' + texto); avisar(doc, ico + ' ' + titulo, texto, url, est=est)
    if d['pc']['internetMs'] >= 0: soltar_guardados(doc, est)
    try: estadisticas(d, est, DATOS_HOY)
    except Exception as ex: log('Estadísticas: %r' % ex)
    guardar_estado(est)
    return d

if __name__ == '__main__':
    if VER:
        d = vuelta(leer_previos())
        for k, a in sorted(d['aparatos'].items(), key=lambda x: (not x[1]['encendido'], x[1]['tipo'])):
            print(('🟢' if a['encendido'] else '⚫'), a['icono'], a['sugerido'].ljust(30), a['ip'].ljust(15), json.dumps({x: a[x] for x in ('tele', 'papel') if x in a}, ensure_ascii=False))
        print('PC:', d['pc'])
        if 'una' in ARGS: subir(d); print('Subido a la nube ✓')
        sys.exit(0)
    import ctypes
    k32 = ctypes.WinDLL('kernel32', use_last_error=True)
    k32.CreateMutexW.restype = ctypes.c_void_p; k32.CloseHandle.argtypes = [ctypes.c_void_p]
    _m = k32.CreateMutexW(None, False, 'MiCasa_vigilante')
    if ctypes.get_last_error() == 183: sys.exit(0)
    log('Mi Casa en marcha (%s)' % VERSION)
    previos, est, ultima, sin_red = leer_previos(), cargar_estado(), 0, False
    est['ultimaVuelta'] = 0   # recién arrancado: primeras vueltas con calma

    def ordenes():   # aparte, para que las teles contesten aunque se esté mirando el wifi o midiendo la velocidad
        while True:
            try: atender_ordenes(previos)
            except Exception as ex: log('Error en las órdenes: %r' % ex)
            time.sleep(15)
    threading.Thread(target=ordenes, daemon=True).start()
    try:   # avisos de canciones nuevas de Mi Música, en su propio hilo (20/12/2026): si falla, la casa sigue igual
        import musica; threading.Thread(target=musica.bucle, args=(log,), daemon=True).start()
    except Exception as ex: log('Mi Música sin avisos: %r' % ex)

    MIOS = [x for x in (os.path.join(AQUI, y) for y in ('casa.py', 'cast.py', 'push.py', 'musica.py')) if os.path.exists(x)]
    def fechas(): return [os.path.getmtime(x) for x in MIOS]
    version = fechas()
    while True:
        try:
            if time.time() - ultima >= 120:
                ultima = time.time()
                previos = una_vuelta(previos, est)['aparatos']
                sin_red = False
        except OSError as ex:
            if getattr(ex, 'winerror', None) in (10051, 10065):   # el wifi del PC aún no está: se prueba otra vez en 15 s
                ultima = 0
                if not sin_red: log('El PC aún no tiene wifi: espero'); sin_red = True
            else: log('Error: %r' % ex)
        except Exception as ex: log('Error: %r' % ex)
        try:   # si se ha mejorado el programa, se vuelve a abrir solo con la versión nueva
            if fechas() != version and time.time() - max(fechas()) > 10:
                version = fechas()
                for x in MIOS: compile(open(x, encoding='utf-8').read(), x, 'exec')
                log('Programa nuevo: me reinicio')
                k32.CloseHandle(_m)
                subprocess.Popen([sys.executable, os.path.join(AQUI, 'casa.py')], cwd=AQUI, creationflags=0x08000000)
                os._exit(0)
        except Exception as ex: log('No me pude reiniciar: %r' % ex)
        time.sleep(15)
