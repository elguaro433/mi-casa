# Mi Casa — guía para retomar el trabajo

Antes de tocar nada, lee este archivo entero. Se escribió el 14/12/2026 al terminar de montarlo todo.

## Cómo es el usuario
- Habla español y no es técnico: pasos cortos, una cosa cada vez, y nada de jerga.
- Usa un **iPhone**. El PC de casa es un **portátil con Windows**: enchufado nunca se duerme; con batería, a los 15 min (no se ha cambiado).
- Este repositorio es **público** (GitHub Pages). Nunca subas aquí teléfonos, la clave familiar, su id ni direcciones MAC.

## Qué es
**Mi Casa** es una app web para el móvil (PWA): https://elguaro433.github.io/mi-casa/ (repo `elguaro433/mi-casa`, rama `main`).
El **PC de casa** mira el wifi y escribe en la nube familiar. La app del móvil lo lee.

```
 Aparatos de casa ──(wifi)──> casa.py en el PC ──(Firestore REST)──> familias/<id>/appdata/mi-casa ──> app del móvil
 app del móvil ──(escribe ordenes.<id>)──> nube ──(casa.py lo mira cada 15 s)──> tele (Cast)
 casa.py ──(Web Push, push.py)──> Apple/Google ──> notificación en el móvil
```

## La nube (Firebase / Firestore)
- Proyecto `familia-diaz-gonzalez`, compartido con **todas** las apps de la familia: calendario, finanzas, impresora 3D, mi trabajo…
- Ruta: `familias/<id>/appdata/<doc>`. `<id>` se calcula con PBKDF2 a partir de la **clave familiar**, la misma del calendario.
  - En el PC está en `C:\Users\hpint\Desktop\Proyectos\Familia\.clave_familiar_id`, fuera de cualquier repo.
  - En el móvil, en `localStorage['familiadiaz_fam']`.
- El cupo es **gratuito** (unas 50.000 lecturas al día para todo el proyecto). No hagas consultas frecuentes: el PC lee las órdenes cada 15 s y hace una vuelta completa cada 2 min.
- REST desde Python:
  - Varios campos: `updateMask.fieldPaths` repetido, uno por campo.
  - Borrar un campo: PATCH con la máscara del campo y sin el campo en el cuerpo.
  - Leer solo unos campos: `mask.fieldPaths`.

### Campos de `appdata/mi-casa`

| Campo | Quién escribe | Qué es |
|---|---|---|
| `aparatos.<id>` | PC | `id` = sha1(MAC)[:10]. `ip, tipo, icono, sugerido, fabricante, red, encendido, visto`, más `tele{app,texto,volumen,silencio}` y `papel{modelo,estado,toner[],avisos[]}` |
| `pc` | PC | `visto`, `internetMs` (-1 = sin internet), `tarda`, `copia` (fecha de la última copia), `version` (`VERSION` de casa.py; si falta, la app pide reiniciar el PC) |
| `nombres.<id>` | móvil (y PC con la orden `soy`) | `{nombre, dueno, sala, oculto, conf}`; `conf` = `nuestro` o `ajeno` |
| `ordenes.<oid>` | móvil | `{aparato, accion, valor?, t ISO}`. Acciones: `pausa, sigue, subir, bajar, volumen, silencio, parar, probar, soy` (`soy` lleva `host` y `dueno`). El PC la hace y la borra; si tiene más de 2 min, la descarta |
| `ultimaOrden` | PC | `{id, texto, t}`: respuesta que el móvil enseña como aviso |
| `suscripciones.<sid>` | móvil | Web Push: `{endpoint, p256dh, auth, nombre, alta, no[], silencio{de,a}}` (`no` = categorías apagadas, ver `CATEGORIAS` en casa.py y `CATS` en index.html). El PC borra las caducadas (404/410) |
| `eventos[]` | PC | Últimos 60: `{t, ico, texto}` |
| `internet.cortes[]` | PC | `{desde, hasta, min}` |
| `velocidad[]` | PC | 90 días: `{t, bajada, subida, ping}` |
| `resumen` | PC | `{desde, hasta, t, lineas[]}`: domingos desde las 19:00 |
| `compra.<id>` | móvil | `{id, texto, hecho, t}` |
| `tareas.<id>` | móvil | `{id, texto, cada (días), ultima 'AAAA-MM-DD'}` |

La app también **lee** otros documentos:
- `appdata/calendario-eventos`: campo `eventos`; no se enseña lo `privado` ni lo `soloElibel`.
- `appdata/impresora-3d`: `envivo` e `impresiones`.

### `appdata/mi-casa-datos` (estadísticas, desde el 19/12/2026)
- `dias.<AAAA-MM-DD>` lo escribe el PC cada 10 min (60 días): `pc, netOk, netNo` (minutos), `netMs/netN` (media), `on.<id>` (minutos conectado), `ve.<id>` y `apps.<nombre>` (minutos viendo la tele), `avisosOk/No`, `ordenesOk/No`. Copia local: `estadisticas.json` (fuera de git).
- `uso.<AAAA-MM-DD>.<pestaña o acción>` lo suma la app, sin decir qué móvil. La app solo lee este documento al abrir 📊 Datos.
- **Los móviles no se cuentan a propósito** (diría quién está en casa).

## Archivos

| Archivo | Para qué |
|---|---|
| `index.html` | La app entera (HTML+CSS+JS, sin compilar). Pestañas: 🏠 Casa · 🛒 Compra · 📋 Tareas · 🔔 Avisos · 📊 Datos. Lleva `APP_VERSION` |
| `sw.js` | Service worker «red primero» + manejo de push. **Sube el nombre de `CACHE` (`micasa-N`) en cada publicación** |
| `manifest.json`, `icon-*.png` | PWA (los iconos se dibujaron con PIL) |
| `casa.py` | Programa del PC. `python casa.py prueba` = mira sin subir; `una` = mira y sube; sin argumentos = bucle infinito (mutex `MiCasa_vigilante`) |
| `cast.py` | Chromecast / teles con Cast: `estado(ip)` y `ordenar(ip, accion, valor)` (Cast v2 por TLS 8009, protobuf a mano) |
| `push.py` | Web Push (RFC 8291 aes128gcm + VAPID ES256) con `cryptography`. Clave privada en `.vapid.pem` (**fuera de git; si se pierde, hay que reactivar los avisos en cada móvil**). La pública está en `index.html` (`VAPID`) |
| `musica.py` | **Avisos de canciones nuevas de Mi Música** (desde el 20/12/2026). Lo arranca `casa.py` en un hilo aparte: si falla, Mi Casa sigue igual. Lee `appdata/musica-avisos-<persona>` (en la carpeta de siempre de Mi Música, **no** en la de `.clave_familiar_id`), cifrado con la llave de `Familia\.informes_clave_privada.pem`; mira los lanzamientos en Apple cada 8 h de 10:00 a 22:00 y avisa con `push.py`. `python musica.py prueba` = enseña quién está apuntado, sin mandar nada. También mira cada 2 h los últimos vídeos de los canales de YouTube de esos cantantes (RSS oficial, sin cuenta) y los deja cifrados para cada móvil en `appdata/musica-youtube-<persona>` (estante «Nuevo en YouTube», app 2.36). Personas: los padres y, desde la app 2.37, los dos niños (`NINOS`): a ellos nada marcado como explícito en Apple ni con palabras feas (`FEAS`), y solo de 10:00 a 20:00 (lo que salga más tarde espera a la mañana). Memoria: `musica_estado.json`; el id de la carpeta de Mi Música: `.nube_musica_id` (los dos fuera de git) |
| `Vigilar casa.vbs` | Lanza `casa.py` sin ventana (lo normal es que lo lance la tarea, ver abajo) |
| Archivos fuera de git | `casa.log` (registro, se recorta solo), `estado_local.json` (qué avisos ya se mandaron, aparatos conocidos, cortes), `fabricantes.json` (lista OUI del IEEE; se descarga con User-Agent, sin él da 418) |

## Qué hace `casa.py` en cada vuelta (cada 2 min)
1. **Barre el wifi** (/24) con un UDP a cada IP, sin lanzar `ping`, y lee `arp -a`.
2. Mira puertos y nombres y **clasifica** cada aparato (`clasificar()`): router, 3D (puerto 18088), enchufe Xiaomi (`cuco-plug`), cámaras Xiaomi o Ezviz, HP (IPP 631), Chromecast o tele (8009; nombre con `eureka_info`), Alexa (Amazon), Tuya (6668), Switch y móviles (MAC privada).
3. **HP:** tóner por IPP (Get-Printer-Attributes). **Teles:** estado por Cast.
4. **Eventos y avisos push:**
   - aparato nuevo;
   - cámara caída 5 vueltas seguidas (`CAM_VUELTAS`, unos 10 min), y cuando vuelve. Las 3 primeras vueltas tras encender o despertar el PC no cuentan (antes daban falsas alarmas);
   - internet que vuelve (con los minutos que estuvo caído);
   - tóner ≤ 15 %;
   - impresora 3D que debería haber terminado (`inicio` + `horas` de la impresión), hasta 12 h después por si acabó con el PC apagado;
   - tareas del día (una vez al día desde las 9:00).
   - Sin nube, los avisos se guardan en `estado_local.json → pendientes` y salen al volver.
5. Una vez al día desde las 10:00: **velocidad** (Cloudflare, 50 MB de bajada y 10 MB de subida). Ojo: si la VPN Outline está encendida, mide la VPN.
6. Una vez por semana: **copia de seguridad** de todos los `appdata` (menos `backup-*`) en `C:\Users\hpint\Desktop\Proyectos\Familia\copias_nube\AAAA-MM-DD\`. Se guardan las 12 últimas.
7. Además, en un hilo aparte, cada 15 s mira `ordenes` y las cumple.
8. Si cambian `casa.py`, `cast.py`, `push.py` o `musica.py`, el programa se reinicia solo en menos de 1 min (desde el 19/12/2026).

## Arranque en el PC
- La tarea de Windows **«Impresora3D - envios»** se ejecuta al iniciar sesión y **cada 30 min**. Ejecuta `..\Impresora3D\Vigilar envios.vbs`, que lanza tres programas:
  - `Impresora3D\envios.py`
  - `Impresora3D\impresora_lan.py`
  - `MiCasa\casa.py`
- Cada programa tiene un mutex, así que **nunca hay dos copias**.
- Se usa el Python del usuario: `%LOCALAPPDATA%\Programs\Python\Python313\pythonw.exe`. Es el que tiene `cryptography`; el Python de la Microsoft Store no la tiene.
- **Para aplicar cambios:** parar solo esos `pythonw` (filtrando la línea de comandos por `MiCasa\casa.py`, `envios.py` o `impresora_lan.py`) y `Start-ScheduledTask -TaskName "Impresora3D - envios"`.
- **Para ver si van:** `OpenMutexW` de `Impresora3D_envios`, `Impresora3D_lan` y `MiCasa_vigilante`, o mirar `casa.log`.

## Cómo probar sin estropear nada
- **App:** `python -m http.server 8791 --bind 127.0.0.1` en esta carpeta.
  - Volcar los datos reales a `_prueba_datos.json` (está en .gitignore; **bórralo antes de hacer commit**).
  - Inyectar en `C` con `FAM=null` para que no escriba en la nube, a tamaño iPhone 393×852.
- El navegador integrado de Claude **no permite service workers**: da «unknown error fetching the script» incluso con un archivo correcto. Para comprobar el SW y el push hay que usar Chrome de verdad. El 14/12 en Chrome iban bien: `micasa-4` e `impresora3d-14`.
- **Teles:** solo órdenes inofensivas, por ejemplo poner el **mismo** volumen que ya tienen.
- Las **simulaciones** con funciones falsas escriben en `casa.log`: limpia esas líneas después.
- **Publicar:**
  1. `git push`.
  2. Esperar con curl hasta ver la nueva `APP_VERSION` en `https://elguaro433.github.io/mi-casa/index.html`.
  3. Reiniciar `casa.py` si cambió.
- El repo se creó con la API de GitHub usando la credencial de git (`git credential fill`). `gh` no tiene sesión iniciada.

## Las otras apps de la familia (accesos desde la portada)

| App | Enlace | Carpeta |
|---|---|---|
| Calendario | https://elguaro433.github.io/calendario-familia/ | `Proyectos\Familia\Calendario` (tiene sus propios avisos push: **no** los repitas desde Mi Casa) |
| Finanzas | https://elguaro433.github.io/familia-diaz-gonzalez/ | `Proyectos\Familia\FamiliaDiazGonzalez\app` |
| Impresora 3D | https://elguaro433.github.io/impresora-3d/ | `Proyectos\Personal\Impresora3D` (lee su `CLAUDE.md` y `GUIA_SLICER_NEXT.md`) |
| Mi Música | https://elguaro433.github.io/mi-musica/ | `Proyectos\Personal\MiMusica` |
| Mi Trabajo | https://elguaro433.github.io/mi-trabajo/ | `Proyectos\Personal\MiTrabajo` |
| Aventura Espacial | https://elguaro433.github.io/aventura-espacial/ | `Proyectos\Familia\AventuraEspacial` |

## Aparatos de casa (inventario del 14/12/2026, unos 21)
- **Red:** router Xiaomi (.1) y un repetidor Xiaomi.
- **Enchufes:** 2 Xiaomi (`cuco-plug`) y 2 aparatos ESP/Tuya.
- **Cámaras:** 2 Xiaomi/Imilab y 1 Ezviz.
- **Altavoces:** 2 Amazon Echo.
- **Teles:** Chromecast «Dormitorio principal» y la tele Vestel «TV del dormitorio».
- **Impresoras:** HP Color LaserJet Pro MFP 3302 y la Anycubic Kobra S1 Max.
- **Otros:** Nintendo Switch y móviles.

## Decisiones tomadas
- **Modo LAN de la impresora 3D:** preparado (`Impresora3D\impresora_lan.py`) pero **apagado a propósito**. Activarlo desvincula la impresora de la nube de Anycubic y volver atrás no es seguro. El usuario decidió dejarlo así.
- **«Quién está en casa»** (seguir los móviles): **no se hizo**. Lo tiene que decidir la familia.
- **Contraseñas y cuentas** (Xiaomi, Tuya, Ezviz, Amazon, Anycubic): Claude no las usa. Las introduce el usuario.
- **Calendario:** Mi Casa solo lo muestra (7 días). No manda avisos, para no repetir los suyos.

## Pendiente
- **Del usuario en el iPhone:**
  - instalar Mi Casa en la pantalla de inicio;
  - activar los avisos y mandar el de prueba (**push en un iPhone real aún sin comprobar**);
  - «Ver el tiempo de aquí»;
  - poner nombre a los aparatos.
- **Con las cuentas del usuario (cuando quiera):**
  - Enchufes Xiaomi: encender/apagar y consumo. Con eso: seguridad de la impresora 3D (cortar si gasta raro o se pasa de horas), modo «salgo de casa» y horarios.
  - Tuya, cámaras con imagen y que Alexa hable.
- **1.7 (19/12/2026):** dueño de cada aparato (`nombres.<id>.dueno`, sin historial de presencia) y tipo `cerradura`: el aparato Ezviz del wifi es la cajita A3 de la cerradura DL01 Pro, no una cámara. Los nombres de red se piden al router por DNS. 
- **1.8 (19/12/2026):**
  - Asistente para poner nombres, portada con los grupos plegados, avisos por móvil con horas de silencio y resumen semanal.
  - Aparatos nuevos: `aparatos.<id>.nuevo` hasta que se diga «Es nuestro» / «No lo conozco». Un `ajeno` que vuelve tras más de 1 h fuera avisa.
  - «Este móvil es mío»: el navegador da su nombre WebRTC (`uuid.local`) y `buscar_movil()` pregunta por mDNS a cada IP. **Sin comprobar en un iPhone real.** Si falla, se pone el dueño a mano.
- **Puerta automática (19/12/2026):** quiere incluirla. Falta saber marca y cómo se abre (en marzo habló de un telefonillo Fermax; 2 aparatos Tuya del wifi están sin identificar). Abrirla desde la app debe llevar un PIN aparte, no solo la clave familiar.
- **Ideas para más adelante:**
  - Home Assistant en un aparato siempre encendido (~100 €) para no depender del PC.
  - Gráfica de consumo eléctrico, cuando estén los enchufes.
