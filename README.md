# Mi Casa

App del móvil con los aparatos de casa: qué está encendido, el tóner de la impresora HP, qué se ve en las teles (Chromecast), la impresora 3D y avisos (cámara desconectada, poco tóner, sin internet).

- **App:** https://elguaro433.github.io/mi-casa/ (en el iPhone: Safari → Compartir → «Añadir a pantalla de inicio»). Pide la clave familiar, la misma del calendario.
- **PC:** `casa.py` mira el wifi cada 2 minutos y escribe en la nube familiar (`familias/<id>/appdata/mi-casa`). Arranca solo con el PC desde `Vigilar casa.vbs` (lo lanza la tarea «Impresora3D - envios»).
- **Mira y maneja las teles** (pausa, volumen, parar). Enchufes, luces y cámaras: hace falta conectar la cuenta de Xiaomi / Tuya / Ezviz (lo hace el usuario).
- **Avisos al móvil** (Web Push con VAPID, `push.py`; clave privada en `.vapid.pem`, fuera de git): impresora 3D terminada, cámara desconectada, internet que vuelve, aparato nuevo, poco tóner y tareas del día (9:00).
- **Pestañas:** Casa, Compra (lista compartida + WhatsApp), Tareas (cada N días), Avisos (activar, historial, cortes de internet).
- **Órdenes:** el móvil escribe `ordenes.<id>`; el PC las mira cada 8 s, las hace y responde en `ultimaOrden`.
- `python casa.py prueba` enseña lo que ve sin subir nada; `python casa.py una` lo sube una vez.
- Nombres y salas de cada aparato se ponen tocándolo en la app (campo `nombres` de la nube).
- Nada privado en este repositorio: la clave familiar vive en `../../Familia/.clave_familiar_id`.
- **Portada:** el tiempo (Open-Meteo, la ubicación se guarda solo en el móvil), el calendario familiar de los próximos 7 días (sin lo privado; los avisos del calendario los manda su propia app) y accesos a todas las apps de la familia.
- **Velocidad de internet:** una vez al día desde las 10:00 (Cloudflare, 50 MB de bajada y 10 MB de subida), guardada en `velocidad` (90 días).
- **Copia de seguridad semanal** de todos los documentos de `appdata` (menos los `backup-*`) en `../../Familia/copias_nube/AAAA-MM-DD/`. Se guardan las 12 últimas.
