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
            while len(buf) < 4: buf += s.recv(4096) or b'!'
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

if __name__ == '__main__':
    import sys
    for ip in sys.argv[1:]: print(ip, estado(ip))
