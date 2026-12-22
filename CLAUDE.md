# CLAUDE.md

Entrypoint de Claude para BillCount.

Leer antes de hacer cambios:

```text
README.md
AGENTS.md
```

## Reglas

- Correr los servicios de Docker en detached (`docker compose up -d`), no en
  foreground. Estado y logs con `docker compose ps` / `docker compose logs`.
  Para apagar: `docker compose down` — **NUNCA `-v`**, borra la base.
- Mantener el proyecto Docker-first y portable.
- Mantener la implementación KISS.
- **Battle-test todo lo que se entrega**: un cambio no está hecho porque compila,
  importa o genera un archivo. Correrlo de punta a punta con entrada real y
  observar el comportamiento (logs, video anotado, conteos, filas en la DB,
  respuestas de la API). Un build verde o un `.pt` generado no son evidencia de
  nada; una salida correcta observada sí.
- **UN cambio chico por vez**: implementarlo, probarlo y confirmar que anda antes
  de empezar el siguiente. Nunca batchear varios cambios.
- Nunca romper lo que ya funciona. Gatear lo nuevo para que el camino existente
  quede igual con la feature apagada.
- Commits y PRs: sin trailer `Co-Authored-By` ni atribución a AI/Claude/Opus.
  Mensajes planos, sin crédito a herramienta ni modelo.
- Seguir buenas prácticas de Python o del lenguaje que se toque.
- Optimizar para video en tiempo real consciente del CPU; producción puede correr
  sin GPU.
- **Nunca** poner información sensible o identificatoria en ningún lado (código,
  configs, docs, mensajes de commit, ni ninguna salida): nada que identifique a
  una persona (caras, datos biométricos, nombres reales) ni a un sistema (nombres
  de equipo, usuarios, IPs privadas, dominios, passwords de RTSP, credenciales,
  claves SSH, rutas absolutas locales, identificadores de cliente). Siempre
  placeholders.
- Antes de pushear, SIEMPRE revisar el diff y confirmar que no contiene nada de
  lo anterior.
- **Los números de serie son datos sensibles.** Son la huella digital de la plata
  de una persona. No copiarlos a logs de debug, issues, ni archivos de ejemplo.
  Los seriales de los tests van inventados.
- No agregar reconocimiento facial, identificación de empleados, Frigate,
  Grafana, React ni arquitectura pesada salvo pedido explícito.

## Contexto del problema

Este sistema lo opera, muy probablemente, la misma persona a la que audita. Eso
cambia los requisitos: la **ausencia** de datos tiene que ser una alarma, no un
hueco silencioso. Por eso existe `detector_heartbeats`. Cualquier feature nueva
se piensa asumiendo un adversario activo con acceso físico a la cámara.

## Pipeline objetivo

```text
cámara fija (FOV chico) -> YOLO (4 keypoints) -> homografía a canvas canónico
  -> crop de la serie -> OCR -> ByteTrack (dedup) -> consenso multi-frame
  -> MySQL -> dashboard
```
