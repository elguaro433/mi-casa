# Notificaciones al móvil (Web Push, RFC 8291 + VAPID RFC 8292), sin servidores de terceros: el PC las manda
# directamente al servicio de avisos del móvil (Apple / Google / Mozilla). Necesita «cryptography» (Python 3.13).
# La clave privada vive en .vapid.pem (fuera de git). La pública va en index.html (VAPID_PUBLICA).
import base64, json, os, ssl, struct, time, urllib.error, urllib.parse, urllib.request
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF, HKDFExpand
from cryptography.hazmat.primitives import hmac

AQUI = os.path.dirname(os.path.abspath(__file__))
CLAVE = os.path.join(AQUI, '.vapid.pem')
SUJETO = 'https://elguaro433.github.io/mi-casa/'

# Raíz con la que firma Apple (web.push.apple.com). Windows solo la baja cuando la pide un navegador y Python no la pide:
# sin ella la conexión falla por certificado. Se AÑADE a las de Windows; la comprobación sigue activa. Caduca en 2038.
RAIZ_APPLE = """-----BEGIN CERTIFICATE-----
MIICiTCCAg+gAwIBAgIQH0evqmIAcFBUTAGem2OZKjAKBggqhkjOPQQDAzCBhTEL
MAkGA1UEBhMCR0IxGzAZBgNVBAgTEkdyZWF0ZXIgTWFuY2hlc3RlcjEQMA4GA1UE
BxMHU2FsZm9yZDEaMBgGA1UEChMRQ09NT0RPIENBIExpbWl0ZWQxKzApBgNVBAMT
IkNPTU9ETyBFQ0MgQ2VydGlmaWNhdGlvbiBBdXRob3JpdHkwHhcNMDgwMzA2MDAw
MDAwWhcNMzgwMTE4MjM1OTU5WjCBhTELMAkGA1UEBhMCR0IxGzAZBgNVBAgTEkdy
ZWF0ZXIgTWFuY2hlc3RlcjEQMA4GA1UEBxMHU2FsZm9yZDEaMBgGA1UEChMRQ09N
T0RPIENBIExpbWl0ZWQxKzApBgNVBAMTIkNPTU9ETyBFQ0MgQ2VydGlmaWNhdGlv
biBBdXRob3JpdHkwdjAQBgcqhkjOPQIBBgUrgQQAIgNiAAQDR3svdcmCFYX7deSR
FtSrYpn1PlILBs5BAH+X4QokPB0BBO490o0JlwzgdeT6+3eKKvUDYEs2ixYjFq0J
cfRK9ChQtP6IHG4/bC8vCVlbpVsLM5niwz2J+Wos77LTBumjQjBAMB0GA1UdDgQW
BBR1cacZSBm8nZ3qQUfflMRId5nTeTAOBgNVHQ8BAf8EBAMCAQYwDwYDVR0TAQH/
BAUwAwEB/zAKBggqhkjOPQQDAwNoADBlAjEA7wNbeqy3eApyt4jf/7VGFAkK+qDm
fQjGGoe9GKhzvSbKYAydzpmfz1wPMOG+FDHqAjAU9JM8SaczepBGR7NjfRObTrdv
GDeAU/7dIOA1mjbRxwG55tzd8/8dLDoWV9mSOdY=
-----END CERTIFICATE-----
"""
def contexto():
    c = ssl.create_default_context(); c.load_verify_locations(cadata=RAIZ_APPLE); return c

b64u = lambda b: base64.urlsafe_b64encode(b).rstrip(b'=').decode()
def d64u(s): s = s.strip(); return base64.urlsafe_b64decode(s + '=' * (-len(s) % 4))

def clave_privada():
    if not os.path.exists(CLAVE):
        k = ec.generate_private_key(ec.SECP256R1())
        open(CLAVE, 'wb').write(k.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    return serialization.load_pem_private_key(open(CLAVE, 'rb').read(), None)

def publica_b64():
    return b64u(clave_privada().public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint))

def _hkdf_extract(sal, ikm):
    h = hmac.HMAC(sal, hashes.SHA256()); h.update(ikm); return h.finalize()
def _hkdf_expand(prk, info, n):
    return HKDFExpand(hashes.SHA256(), n, info).derive(prk)

def cifrar(texto, p256dh, auth):
    ua = d64u(p256dh); secreto = d64u(auth)
    efimera = ec.generate_private_key(ec.SECP256R1())
    as_pub = efimera.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    compartido = efimera.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), ua))
    ikm = _hkdf_expand(_hkdf_extract(secreto, compartido), b'WebPush: info\x00' + ua + as_pub, 32)
    sal = os.urandom(16)
    prk = _hkdf_extract(sal, ikm)
    cek = _hkdf_expand(prk, b'Content-Encoding: aes128gcm\x00', 16)
    nonce = _hkdf_expand(prk, b'Content-Encoding: nonce\x00', 12)
    cifrado = AESGCM(cek).encrypt(nonce, texto + b'\x02', None)
    return sal + struct.pack('!I', 4096) + bytes([len(as_pub)]) + as_pub + cifrado

def vapid(endpoint):
    u = urllib.parse.urlparse(endpoint)
    cab = b64u(json.dumps({'typ': 'JWT', 'alg': 'ES256'}, separators=(',', ':')).encode())
    datos = b64u(json.dumps({'aud': '%s://%s' % (u.scheme, u.netloc), 'exp': int(time.time()) + 12 * 3600, 'sub': SUJETO}, separators=(',', ':')).encode())
    firma_der = clave_privada().sign((cab + '.' + datos).encode(), ec.ECDSA(hashes.SHA256()))
    r, s = decode_dss_signature(firma_der)
    jwt = cab + '.' + datos + '.' + b64u(r.to_bytes(32, 'big') + s.to_bytes(32, 'big'))
    return 'vapid t=%s, k=%s' % (jwt, publica_b64())

def enviar(sub, titulo, texto, url='./', etiqueta=None):
    """sub = {'endpoint','p256dh','auth'}. Devuelve el código HTTP (201 = entregado; 404/410 = suscripción caducada)
    o, si no hubo conexión, un texto con el motivo (sale en casa.log)."""
    cuerpo = json.dumps({'titulo': titulo, 'texto': texto, 'url': url, 'tag': etiqueta or ''}, ensure_ascii=False).encode()
    req = urllib.request.Request(sub['endpoint'], data=cifrar(cuerpo, sub['p256dh'], sub['auth']), method='POST', headers={
        'Content-Encoding': 'aes128gcm', 'Content-Type': 'application/octet-stream', 'TTL': '86400', 'Urgency': 'normal',
        'Authorization': vapid(sub['endpoint'])})
    try:
        with urllib.request.urlopen(req, timeout=15, context=contexto()) as r: return r.status
    except urllib.error.HTTPError as e: return e.code
    except OSError as e: return 'sin conexión: %r' % (getattr(e, 'reason', None) or e)

if __name__ == '__main__':
    print(publica_b64())
