# Mi Casa

App del móvil con los aparatos de casa: qué está encendido, el tóner de la impresora HP, qué se ve en las teles (Chromecast), la impresora 3D y avisos (cámara desconectada, poco tóner, sin internet).

- **App:** https://elguaro433.github.io/mi-casa/ (en el iPhone: Safari → Compartir → «Añadir a pantalla de inicio»). Pide la clave familiar, la misma del calendario.
- **PC:** `casa.py` mira el wifi cada 2 minutos y escribe en la nube familiar (`familias/<id>/appdata/mi-casa`). Arranca solo con el PC desde `Vigilar casa.vbs` (lo lanza la tarea «Impresora3D - envios»).
- **Solo mira.** No enciende ni apaga nada. Para manejar enchufes, luces y cámaras hace falta conectar la cuenta de Xiaomi / Tuya / Ezviz (lo hace el usuario).
- `python casa.py prueba` enseña lo que ve sin subir nada; `python casa.py una` lo sube una vez.
- Nombres y salas de cada aparato se ponen tocándolo en la app (campo `nombres` de la nube).
- Nada privado en este repositorio: la clave familiar vive en `../../Familia/.clave_familiar_id`.
