# Plan: rama `pulse` (dinámica, pack pulse, vídeo real, la mesa del DJ)

Rama `pulse`, creada desde `video-fragments`. Se trabaja por fases y **se para al final de
cada una** (y de cada punto de la D) con las pruebas manuales. En cada fase: tests,
recompilar el exe y sustituir el de `..\auxvj` (avisar antes para cerrar aux), commit y
push de `pulse`. Música: techno / electrónica.

Regla de seguridad para todo lo que se haga: ningún cambio de brillo de pantalla completa
por encima de 3 Hz; los golpes fuertes van en zonas de la pantalla. El `FlashGuard`
(`auxvj/safety.py`) lo impone en el código, activado por defecto. En el directo propio está
desactivado (`display.flash_guard = false` en `live.toml`, `--no-flash-guard` en
`aux-live.bat`): decisión del DJ, la fiesta ya tiene estroboscopios y el público lo sabe.

## Fase A — motor de dinámica + vídeo mono (hecha)

- Vídeo: modo 9 · mono estable (render original, sin temblor, 1×; paleta monocroma
  siguiente en cada drop). Por defecto en `live.toml`, con 260 columnas / `cell = 10`.
- `auxvj/dynamics.py`: `kick`, `kick_hold`, `level`, `drop_glow`, `drive`, `kick_count`.
  Referencias contadas en kicks (64), un drop reinicia la del kick, groove que se cansa.
- Diagnóstico: `--dyn-log`, `--dyn-wav`, `--dyn-replay`, `tools/plot_dynamics.py`.
  Ajustado con un set real grabado (set2.wav).

## Fase B — pack "pulse"

Escenas nuevas `pulse_*`; las originales no se tocan. Regla para todas: break = mínimo y
tranquilo, build = va subiendo, drop = máximo, y entre kick y kick vuelve a bajar.

- `pulse_meter`: barras de espectro con línea de pico que cae despacio, usando level/kick.
- `pulse_rings`: cada kick lanza una onda que se expande y se apaga; en el drop, varias.
- `pulse_tunnel`: el túnel avanza un paso en cada kick y muy despacio en los breaks.
- `pulse_build`: en el build algo que se llena con tension y se acelera (1/4 → 1/8 → 1/16);
  en el drop, estalla.
- `pulse_scope`: osciloscopio fino en calma y grueso en cada kick.
- 2–3 escenas recicladas en versión pulse (p. ej. starfield con salto en cada kick).
- En `live.toml`: `scenes.enabled` = el pack + video.

## Fase C — vídeo real con cortes al beat (`video_real`)

- Fotogramas como imagen escalada a la ventana, no caracteres. Si 640 px se ve pobre en el
  proyector, opción de 960/1280 px en prep_clips, y medir.
- Modos (tecla, con aviso en pantalla): jumpcut (salta 0,2–0,5 s en cada kick), stutter
  (congelado entre kicks, avanza en cada kick), roll (en el build repite el último trozo,
  1 beat → ½ → ¼ → ⅛ según tension; en el drop, fragmento nuevo y reproducción normal).
- Aspecto: base monocroma o tintada con la paleta; en el kick, golpe de contraste o color
  limitado por la regla de seguridad. Fragmentos aleatorios y pin con Ctrl+Alt+J.
- Medir la CPU con Traktor sonando.

## Fase D — la pantalla del DJ, proyectada de forma conceptual (después de la C)

Para después de cada punto (D1, D2).

### D1 — espejo estilizado (`booth`)

- Escena que captura **solo la ventana de Traktor** (Windows Graphics Capture, o `mss`
  recortado a la ventana) a unos 10–15 fps, en un hilo de prioridad baja: la captura nunca
  puede quitarle CPU a Traktor ni frenar el render.
- La redibuja a lo aux: formas de onda de los decks, mezclador, BPM… en caracteres y con la
  paleta, con zonas recortadas y recolocadas (no una copia literal de la pantalla).
- Reacciona con `drive` como el pack pulse.
- Por decidir al empezar: cómo localizar las zonas (coordenadas relativas de la ventana con
  un preset por layout de Traktor, editable), y qué hacer si Traktor está minimizado o en
  otra pantalla (WGC captura ventanas tapadas; `mss` no).

### D2 — mesa conceptual por MIDI (`mixer`)

- Investigar cómo sacar de Traktor Pro 4, con **MIDI Out** en el Controller Manager y un
  puerto virtual **loopMIDI**, los faders, EQ, filtros, play, crossfader y FX de cada deck
  (Generic MIDI device, Out-Commands, valores al mover y al cargar, feedback de la S3 sin
  romper su mapeo nativo).
- Guía de configuración paso a paso en `docs/` (instalar loopMIDI, crear el puerto, añadir
  el dispositivo en Traktor, importar un `.tsi` si se puede generar, comprobar con un monitor
  MIDI).
- Escena `mixer`: dibuja una mesa propia y resalta el control que se mueve
  ("FILTER ▼ DECK B"), con la paleta y `drive`.
- Dependencia nueva probable para leer MIDI (p. ej. `mido` + `python-rtmidi`), solo en
  Windows y opcional: sin ella la escena no se ofrece.
