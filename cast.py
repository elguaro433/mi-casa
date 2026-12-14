# Lee qué se está viendo en un Chromecast / tele con Chromecast (protocolo Cast v2, puerto 8009). Solo lee.
import json, socket, ssl, struct

def _var(n):
    b = bytearray()
    while True:
        x = n & 0x7f; n >>= 7
        b.append(x | (0x80 if n else 0))
        if not n: return bytes(b)
def _campo(num, txt): t = txt.encode(); return _var(num << 3 | 2) + _var(len(t)) + t

def _mensaje(ns, datos, dest='receiver-0'):
    m = _var(1 << 3) + b'\x00' + _campo(2, 'sender-0') + _campo(3, dest) + _campo(4, ns) + _var(5 << 3) + b'\x00' + _campo(6, json.dumps(datos))
    return struct.pack('>I', len(m)) + m

def _leer_var(b, i):
    n = s = 0
    while True:
        x = b[i]; i += 1; n |= (x & 0x7f) << s; s += 7
        if not x & 0x80: return n, i
def _carga(m):
    i = 0
    while i < len(m):
        k, i = _leer_var(m, i); num, tipo = k >> 3, k & 7
        if tipo == 0: _, i = _leer_var(m, i)
        elif tipo == 2:
            l, i = _leer_var(m, i)
            if num == 6: return m[i:i + l].decode('utf-8', 'ignore')
            i += l
        else: return None

def estado(ip, espera=4):
    """{'app': 'YouTube', 'texto': 'título…', 'volumen': 35, 'silencio': False} o {} si está en reposo; None si no responde."""
    ctx = ssl.create_default_context(); ctx.check_hostname = False; ctx.verify_mode = ssl.CERT_NONE
    try:
        s = ctx.wrap_socket(socket.create_connection((ip, 8009), timeout=espera))
    except OSError: return None
    try:
        s.sendall(_mensaje('urn:x-cast:com.google.cast.tp.connection', {'type': 'CONNECT'}))
        s.sendall(_mensaje('urn:x-cast:com.google.cast.receiver', {'type': 'GET_STATUS', 'requestId': 1}))
        buf = b''
        while True:
            while len(buf) < 4:
                t = s.recv(4096)
                if not t: return None
                buf += t
            n = struct.unpack('>I', buf[:4])[0]
            while len(buf) < 4 + n:
                t = s.recv(65536)
                if not t: return None
                buf += t
            m, buf = buf[4:4 + n], buf[4 + n:]
            try: d = json.loads(_carga(m) or '{}')
            except ValueError: continue
            if d.get('type') == 'RECEIVER_STATUS':
                st = d.get('status', {}); vol = st.get('volume', {})
                apps = [a for a in st.get('applications', []) if not a.get('isIdleScreen')]
                r = {'volumen': round((vol.get('level') or 0) * 100), 'silencio': bool(vol.get('muted'))}
                if apps: r.update(app=apps[0].get('displayName', ''), texto=apps[0].get('statusText', ''))
                return r
    except (OSError, ValueError, struct.error): return None
    finally:
        try: s.close()
        except OSError: pass

class _Canal:
    """Conexión Cast abierta para mandar órdenes."""
    def __init__(self, ip):
        ctx = ssl.create_default_context(); ctx.check_hostname = False; ctx.verify_mode = ssl.CERT_NONE
        self.s = ctx.wrap_socket(socket.create_connection((ip, 8009), timeout=5)); self.buf = b''; self.req = 10
        self.mandar('urn:x-cast:com.google.cast.tp.connection', {'type': 'CONNECT'})
    def mandar(self, ns, datos, dest='receiver-0'):
        if 'requestId' not in datos and datos.get('type') not in ('CONNECT', 'PONG'): self.req += 1; datos['requestId'] = self.req
        self.s.sendall(_mensaje(ns, datos, dest))
    def esperar(self, tipo, segundos=5):
        import time
        fin = time.time() + segundos
        while time.time() < fin:
            while len(self.buf) < 4 + (struct.unpack('>I', self.buf[:4])[0] if len(self.buf) >= 4 else 0):
                t = self.s.recv(65536)
                if not t: raise ConnectionError('la tele cerró la conexión')
                self.buf += t
            n = struct.unpack('>I', self.buf[:4])[0]
            m, self.buf = self.buf[4:4 + n], self.buf[4 + n:]
            try: d = json.loads(_carga(m) or '{}')
            except ValueError: continue
            if d.get('type') == 'PING': self.mandar('urn:x-cast:com.google.cast.tp.heartbeat', {'type': 'PONG'}); continue
            if d.get('type') == tipo: return d
        return None
    def cerrar(self):
        try: self.s.close()
        except OSError: pass

RX = 'urn:x-cast:com.google.cast.receiver'
MEDIA = 'urn:x-cast:com.google.cast.media'

def ordenar(ip, accion, valor=None):
    """accion: pausa | sigue | volumen (valor 0-100) | subir | bajar | silencio | parar. Devuelve texto con lo que pasó."""
    c = _Canal(ip)
    try:
        c.mandar(RX, {'type': 'GET_STATUS'}); st = (c.esperar('RECEIVER_STATUS') or {}).get('status', {})
        vol = (st.get('volume') or {}).get('level') or 0
        apps = [a for a in st.get('applications', []) if not a.get('isIdleScreen')]
        if accion in ('volumen', 'subir', 'bajar'):
            nuevo = (int(valor) / 100 if accion == 'volumen' else vol + (0.05 if accion == 'subir' else -0.05))
            nuevo = max(0.0, min(1.0, round(nuevo, 2)))
            c.mandar(RX, {'type': 'SET_VOLUME', 'volume': {'level': nuevo}}); c.esperar('RECEIVER_STATUS', 3)
            return 'volumen %d%%' % round(nuevo * 100)
        if accion == 'silencio':
            mudo = not (st.get('volume') or {}).get('muted')
            c.mandar(RX, {'type': 'SET_VOLUME', 'volume': {'muted': mudo}}); c.esperar('RECEIVER_STATUS', 3)
            return 'silencio' if mudo else 'con sonido'
        if not apps: return 'no se está viendo nada'
        app = apps[0]
        if accion == 'parar':
            c.mandar(RX, {'type': 'STOP', 'sessionId': app['sessionId']}); c.esperar('RECEIVER_STATUS', 3)
            return 'parado ' + app.get('displayName', '')
        if accion in ('pausa', 'sigue'):
            t = app['transportId']
            c.mandar('urn:x-cast:com.google.cast.tp.connection', {'type': 'CONNECT'}, t)
            c.mandar(MEDIA, {'type': 'GET_STATUS'}, t)
            ms = ((c.esperar('MEDIA_STATUS') or {}).get('status') or [{}])
            if not ms or 'mediaSessionId' not in ms[0]: return app.get('displayName', '') + ' no deja pausar desde fuera'
            c.mandar(MEDIA, {'type': 'PAUSE' if accion == 'pausa' else 'PLAY', 'mediaSessionId': ms[0]['mediaSessionId']}, t)
            c.esperar('MEDIA_STATUS', 3)
            return ('pausado ' if accion == 'pausa' else 'sigue ') + app.get('displayName', '')
        return 'orden desconocida'
    finally: c.cerrar()

if __name__ == '__main__':
    import sys
    for ip in sys.argv[1:]: print(ip, estado(ip))
