# Phidias's Hoard

Estudio de esculpido para impresión 3D: pone detalle real en cualquier pieza y convierte escenarios low-poly de juegos en modelos de alta resolución. [English](README.md)

![Phidias's Hoard](app-icon.png)

## Qué es

Estudio de esculpido de la familia Hoard. Abre las piezas que imprimes (STL, 3MF) y esculpe en las caras que elijas un
material o una imagen, con la profundidad en milímetros y sin tocar las caras que tienen que encajar. También abre
escenarios low-poly sacados de juegos y los convierte en un modelo de alta resolución: el relieve que el juego solo dibuja en sus texturas (grietas, juntas entre
bloques, escalones, las líneas de una columna, tejas) se talla en la malla, al tamaño al que vas a imprimir y en
milímetros.

## Qué hace

- **Zonas en cualquier pieza.** Pulsa una cara de un STL, un 3MF o un modelo con texturas y esculpe ahí madera, piedra, ladrillo, escamas u otro de los doce dibujos. Eliges el tamaño, la profundidad, el giro, el borde y si va hacia dentro (las medidas de fuera no cambian), hacia fuera o las dos cosas. En una pieza redonda el dibujo la rodea y cierra sin costura. Una zona lisa protege lo que tiene que encajar. En pantalla son la tarjeta **Zonas** del proyecto abierto.
- **Imágenes en relieve.** Suelta un dibujo, un logotipo o un mapa de alturas sobre la pieza y sale en relieve, a su tamaño en milímetros. Puede rodear la pieza, y el dibujo que hubiera sigue alrededor. **Poner una imagen** en una zona hace lo mismo sin soltar nada.
- **El relieve antes de esculpir.** En **Relieve** se ve en segundos lo que sale y lo que se talla sobre la pieza, con sus medidas, su volumen y su peso impreso antes y después.
- **Propuestas.** Lo que propone un agente se ve sobre la pieza y se conserva, se descarta o se deshace cambio a cambio. Esperan en **Cambios propuestos**, encima de las zonas. **Abrir un archivo**, en la biblioteca, abre un modelo de este ordenador, y **Cortar** y **Escaneos**, en la barra de arriba, abren sus páginas.
- **Figuras de un personaje, un lugar o un objeto.** Al esculpir o remodelar con IA, **Elegir del mundo** escribe cómo es alguien o algo de un mundo de la familia en el momento de la historia que elijas. Bajo el visor, **Qué representa** lo dice de la pieza, y avisa si un capítulo posterior la deja atrás.
- **Cortar para imprimir.** Abre una figura (STL, 3MF, OBJ, PLY, GLB, glTF o DAE) y propone por dónde partirla: cuellos, muñecas, colas, el nacimiento de cada miembro y lo que no cabe en la cama, con el soporte que quita cada corte.
  - Añade tus cortes con el **anillo**, que se lleva a lo más fino del miembro que pulsas, o con una **línea** que sigue los pliegues de la superficie. Un corte se mueve y se inclina sobre la propia figura y afecta solo a su miembro o a la figura entera.
  - Cada corte lleva su unión: espiga, pasador suelto, imán, filamento de 1,75 mm, rótula o pegamento. Phidias mide el sitio que hay, elige tamaño y forma, deja la holgura, graba un número en las dos caras y comprueba que las piezas entran sin tocarse.
  - Las piezas se ven abiertas, juntas o en sus camas, tumbadas como menos soporte piden. Salen un 3MF por cama, un STL por pieza y una hoja de montaje, o van a la cola de impresión de la familia. Los colores del fichero se conservan.
- **Variantes de proyecto.** Crea una variante en **Resultados** para probar otras recetas, decisiones por pieza o ajustes de impresión. El estudio abre la variante con sus propios resultados y un enlace al proyecto de origen.
- **Comparación de mallas.** Usa **Comparar** para ver la malla actual y otra malla, incluida la original, con el mismo encuadre isométrico. El informe muestra las dimensiones X, Y y Z en milímetros y las diferencias de recetas.
- **Inspección de mallas.** Usa **Inspeccionar malla** antes de exportar para ver las dimensiones, el recuento de vértices y triángulos, los bordes abiertos, las aristas con más de dos caras, los conflictos de orientación y los triángulos degenerados.
- **Navegación por proyectos.** Filtra la lista por nombre. Los enlaces de familia cargan primero el proyecto solicitado y en pantallas estrechas el estudio muestra la vista 3D antes que los controles.

- **Escaneos** (`/scan.html`): abre el escaneo de un objeto real (PLY, OBJ, GLB, STL, 3MF o nube de puntos XYZ, también dentro
  de un ZIP) y sale una pieza cerrada, a su tamaño de verdad. Los pasos son quitar la mesa, quitar lo suelto, alisar el ruido sin
  redondear cantos, completar por simetría, cerrar agujeros, base plana, malla estanca y reducir triángulos. Cada paso se apaga o
  se ajusta, dice en milímetros lo que ha hecho y se ve en el modelo con el antes y el después a los lados de una cortina o con lo
  que ha movido pintado encima. Si no acierta con la mesa se marcan tres puntos, y los trozos se quitan o se conservan pulsándolos.
  - **Escala**: dos puntos de la pieza y lo que miden de verdad, o una moneda, fijan el tamaño. Vale para todos los pasos y para
    los archivos.
  - Lo que el escáner no vio se cierra siguiendo la superficie de alrededor, con un límite para que no se hinche, y con la otra
    mitad del objeto cuando es simétrico.
  - La pieza se descarga en 3MF, STL, GLB o PLY (los dos últimos con los colores del escaneo) o se abre como proyecto para esculpir.
- **Remodelado** (la forma principal de trabajar): el modelo del juego se despieza y cada pieza se construye de nuevo
  con operaciones de modelado de Blender, dando prioridad a los quads y usando el original como referencia de medidas y
  posiciones. Los tejados a cuatro aguas llevan tejas de medio punto, limatesas, faldón cóncavo y aleros levantados.
  Los cuerpos llevan pilares, vigas y un panel rehundido, celosía o puerta en cada vano. Las piezas torneadas
  (agujas, columnas) siguen su propio perfil y salen redondas, como prisma con sus mismos lados o como anillo con
  su hueco. Las losas y peanas siguen su perfil con biseles. Las vigas y limatesas siguen su línea, recta o curva.
  Las escaleras llevan peldaños. El resto de piezas se pueden conservar y limpiar. Un tejado con los aleros curvos
  se puede reconstruir con esa curva medida y completar por debajo. Un tejado con una plataforma o una trampilla
  puede conservar su forma y recibir las tejas a lo largo de sus faldones. Las piezas conservadas y esos tejados pueden cerrar un lado exterior cuando el borde forma un bucle simple, plano y amplio (que cubre al menos el 80 % de la pieza en los dos ejes de ese plano); una pieza conservada con grosor explícito omite ese cierre. Pon **Completar lado ausente** a 0 en los controles de la pieza o usa
  `cap: 0` en `remodel_set` para dejar el borde abierto. Algunos constructores
  modelan en las caras lo que dibujan las texturas (paneles, marcos, bandas, juntas). En los quads alineados, la
  retícula sigue los téxeles donde cambia la altura, con escalones hacia fuera y hacia dentro. Los triángulos y los
  mapeados girados pueden usar una retícula fina de quads (coronas, ménsulas, ornamentos). Las figuras de facetas
  planas (estatuas, animales) se pueden redondear en una superficie de quads pequeños que recoge las plumas, los
  ojos y los pliegues dibujados en la textura. Las comprobaciones de forma limitan constructores como los de bloques, tejados a cuatro aguas y
  piezas torneadas a las piezas compatibles. El modelo de visión de la familia puede elegir qué es cada tipo y sus
  parámetros, mirar el resultado junto al original y corregirlo (**Remodelar con IA**). Las piezas con la misma forma
  son un tipo. Eliges qué es cada tipo y sus parámetros (tejas por lado, vanos, barrotes,
  segmentos). Si la textura tiene una repetición clara, Phidias propone el recuento de tejas, vanos y barrotes a
  partir de su mapeado en la pieza. El resultado es un `.blend` con objetos separados y biseles como modificadores,
  y un OBJ con los modificadores aplicados. El estudio indica cuántos quads, triángulos y n-gons hay. La vista 3D
  y las imágenes pueden mostrar las aristas de la malla remodelada.
- **Biblioteca**: dile en qué carpetas guardas los modelos. Lista cada STL, 3MF, OBJ (con su MTL y texturas), Collada (`.dae`),
  GLB, glTF, FBX y `.blend` que encuentra, también dentro de zips, agrupados por carpeta. Agrupa los sueltos por grupo, carpeta y nombre base, y lo que hay dentro de cada ZIP por su carpeta interna y nombre base; en los dos casos, una carpeta llamada `OBJ` (en mayúsculas o minúsculas) cuenta como su carpeta padre. Un suelto oculta cualquier entrada de un ZIP del mismo grupo con el mismo nombre base, aunque esté en otra carpeta.
  El orden de preferencia es GLB, glTF, Collada, OBJ, FBX y `.blend`.
- **Proyecto**: al abrir un modelo lee su geometría y sus materiales y propone una receta para cada material. Si el
  modelo está en un ZIP, Phidias extrae en el proyecto la carpeta que lo contiene y sus subcarpetas. Si esa ruta
  termina en `/obj` (sin distinguir mayúsculas), extrae la carpeta superior. Si el modelo está en la raíz del ZIP,
  extrae todo el archivo. Omite las entradas que quedarían fuera del directorio de extracción. Los archivos sueltos
  se leen desde su ubicación original.
- **Recetas por material**
  - *Mapa de normales*: cuando el juego trae uno utilizable, el relieve se integra a partir de él sobre la propia malla, así que
    funciona igual con texturas en mosaico, mitades en espejo y atlas horneados.
  - *Relieve*: se talla lo que la textura dibuja más oscuro que lo que lo rodea (juntas, grietas, estrías) y sus
    zonas claras y oscuras se convierten en bultos suaves. Las texturas pequeñas en mosaico se amplían para que una
    línea de un píxel sea una ranura con paredes inclinadas. Los atlas horneados mantienen su resolución y usan el
    contraste local.
  - *Relieve estimado* (`depth`): estima relieve relativo a partir del color con un modelo Depth Anything V2 local.
    Procesa hasta 24 regiones, de mayor a menor, y omite las muy pequeñas. La profundidad del material ajusta la
    amplitud.
  - *Solo líneas*, *liso* (agua, cristal, colores planos) y *quitar* (planos de sombra, llamas, brillos).
  - *Escalones*: una rampa cuya textura dibuja escalones pasa a tener escalones de verdad, con huellas planas y
    contrahuellas, tantos como dibuja la textura (o el número que le des).
  - *Copa con volumen*: los árboles y arbustos dibujados en láminas planas o cruzadas pasan a ser volúmenes cerrados
    con el contorno de sus láminas y bultos del tamaño de las hojas. El resultado da su volumen, dice si están
    cerrados y cuáles no sujeta nada.
  - *Recortar por transparencia*: vallas, barandillas, hierba y celosías pierden lo que la textura deja
    transparente. Las láminas restantes pueden recibir grosor para imprimirlas.
  - Profundidad en milímetros, inversión y suavizado por material según la receta. La vista previa del material
    muestra la textura, el mapa de normales y el mapa de alturas estimado de la receta.
- **Detalle añadido**: un material que se conserva puede recibir detalle esculpido que su textura no trae, puesto
  a tamaño real en milímetros sean como sean sus UV: roca, grietas, adoquines, ladrillo, tablas, tejas, corteza, ondas
  y estrías de columna, madera tallada, escamas y musgo. Las estrías siguen el fuste y las tejas siguen la pendiente.
- **Dirigido por el modelo**: un botón deja el esculpido en manos del modelo con visión de la familia. Mira cada
  material y dice qué es, elige receta, profundidad, recortes y detalle añadido, y compara cada prueba con el
  original y con la prueba anterior. Puede pedir primeros planos de un material o una zona antes de decidir
  si rehace el esculpido. Puedes decirle con palabras lo que quieres. Lo que decidió y por qué queda guardado en el proyecto.
- **Esculpido** (la otra forma: desplazamiento sobre una malla densa de triángulos): la malla se refina solo donde el relieve lo pide, hasta el detalle más fino que le indiques (0,2 a
  0,3 mm para filamento, 0,1 mm para resina), dentro de un presupuesto de triángulos. Si el detalle no cabe, se
  reparte por igual y te indica el detalle alcanzado. El refinado comparte los cortes de las aristas entre triángulos vecinos para
  evitar abrir juntas.
  **Cancelar trabajo** en la barra de progreso detiene el esculpido o la dirección en el siguiente punto de
  control. Phidias conserva el último esculpido terminado.
- **Suelo macizo**: las caras que miran hacia arriba sin nada debajo se pueden cerrar en un bloque con base maciza.
  Usa Blender para grabar un nombre en la peana rectangular o redonda y abrir un alojamiento circular para la
  figura con el diámetro y la profundidad que indiques en milímetros.
- **Sólido cerrado** (**Cerrar malla**) parte del esculpido. Si no tiene bordes abiertos, une sus cuerpos en segundos y
  conserva todo el detalle. Si los tiene, Blender da grosor a las láminas sueltas y remalla por vóxeles. Cuenta los bordes abiertos. Rellena las cavidades selladas por defecto y conserva los pasos abiertos
  al exterior. Desmarca **Rellenar cavidades al cerrar** para dejar las cavidades. Los cuerpos desconectados pueden
  quedar separados. Usa `close_start` con un `bridge_gap_mm` positivo para unir cuerpos cercanos con puentes de 2 mm
  y comprueba las distancias indicadas en el resultado.
- **Asset de juego**: pasa el resultado de alta resolución (el sólido cerrado si existe, si no el esculpido) a una
  malla ligera para un motor de juego, con Blender en segundo plano. Usa QuadriFlow para obtener quads y recurre
  al colapso de aristas si falla, que también puedes elegir. Genera las UV y hornea un mapa de normales en espacio
  tangente y otro de oclusión ambiental. Elige el esculpido o el sólido cerrado como origen, el número de caras
  objetivo, la resolución, las muestras de oclusión y el tamaño. Exporta GLB (con ambos mapas), FBX o los dos, en
  metros y con la base en el suelo. Los mapas también se guardan en PNG.
  En **Comparar superficies** consulta la distancia en ambos sentidos entre el origen (A) y la malla ligera (B),
  la variación de tamaño por eje y los triángulos con UV inválidas, sin área o fuera de cuadro. El mapa de
  comparación descargable usa milímetros antes de escalar para el juego. Los círculos marcan las mayores
  distancias medidas. Los detalles pequeños pueden quedar entre muestras.
- **Vista 3D e imágenes**: consulta el original, el remodelado, el esculpido, el sólido cerrado y el asset de juego
  en el navegador. `model_look` devuelve una imagen sombreada a partir de la geometría, desde el ángulo que elijas,
  ampliada sobre un punto o junto al original.
- **STL** en milímetros con la base en z = 0. Descárgalo o guárdalo en la carpeta de exportación (`export_dir` en
  `settings_set`). Por defecto se usa `Phidias` junto al origen para archivos locales y `exports/` dentro del
  directorio de datos para relevos de pose del Hub.
- **Archivos de impresión**: el estudio descarga un 3MF con los materiales guardados por cara del esculpido. Un
  sólido estanco se parte en segundos por un plano X, Y o Z, con encajes opcionales donde hay sitio y holgura ajustable. Descarga los dos
  STL o un 3MF con las dos piezas separadas. La API de agentes también exporta un 3MF de un color del sólido cerrado.

## Conexión con Faustus y Hoard Hub

**Direcciones de familia.** Los proyectos, orígenes de biblioteca, materiales y resultados tienen direcciones estables declaradas en `faustus-plugin.json`. Se pueden copiar desde **Familia** o la ficha de material. Un enlace de familia abre y resalta el destino exacto y permite volver a la lista si el elemento ya no existe. **Relacionado en la familia** usa el nombre guardado del proyecto para consultar la memoria central. Los enlaces del registro de dirección del modelo se abren mediante el componente común.

El bloque `x-knowledge` del manifiesto dice a la memoria central de la familia qué sabe esta app: los tipos que escribe (`project`, `export`); los eventos que emite (`phidias.export.completed`). Ver docs/KNOWLEDGE.md del Hub.

Usa **Publicar en la memoria central** para compartir el nombre del proyecto y los enlaces a sus resultados disponibles. El estudio indica qué entradas se han publicado y cuáles están pendientes de enviar.

Usa **Importar de la familia** para abrir un OBJ o GLB desde una dirección de archivo de la familia. Indica la unidad, el eje vertical y la orientación de los ejes. El nuevo proyecto editable conserva la escala, la orientación y el enlace al archivo de origen.

Usa **Enviar a la familia** desde el resultado, o **Enviar piezas a la familia** desde las piezas de impresión, para guardar el archivo en un proyecto de archivos de la familia. El resultado conserva un enlace **Abrir archivo enviado**.

El plugin declara relevos de producción de escenarios remodelados y mallas cerradas de figuras. Las comprobaciones
cubren vistas, orientación, dimensiones y apoyos de impresión. El botón **Faustus** abre el panel compartido del copiloto. Usa
`HOARD_COPILOT=0` para ocultar el panel y el botón.

`faustus-plugin.json` (id `phidias`) registra la aplicación como plugin de Faustus. Hoard Hub la arranca bajo demanda
con el puerto 5251 por defecto y comprueba `GET /api/health`. El puente MCP por stdio (`mcp_server.py`) consulta
`GET /api/agent/tools` y llama a `POST /api/agent/call` con autenticación Bearer y los campos `name` y `arguments`.
`material_look` y `model_look` devuelven imágenes por MCP. Consulta `GET /api/status` para ver las carpetas de
biblioteca, la disponibilidad de Blender y el estado de los trabajos y del modelo con visión.

Para un relevo de impresión, indica a `print_import` un GLB con la pose fijada mediante `piece_id` o la ruta
absoluta `source` con `source_ref`. En ambos casos indica `source_sha256`, `pose`, `size_mm` y `solid_base`. El
puesto lee los IDs con su propia credencial registrada en el Hub de la orden (`HOARD_HUB_URL`).
`print_import_undo` retira o restaura la importación. `print_check` recibe la ruta `path` de un 3MF exportado e
indica bordes abiertos, aristas no manifold, incoherencias de orientación y triángulos degenerados.

| Grupo | Herramientas |
| --- | --- |
| Escaneos | `scan_open`, `scan_list`, `scan_get`, `scan_set`, `scan_measure`, `scan_look`, `scan_export`, `scan_sculpt`, `scan_delete` |
| Biblioteca y proyectos | `status`, `library_scan`, `project_list`, `project_create`, `project_get`, `project_set`, `project_delete` |
| Zonas y relieve | `zone_set`, `zone_remove`, `relief_look`, `part_detail`, `image_on_part` |
| Materiales | `material_look`, `material_set` |
| Esculpido y remodelado | `sculpt_start`, `remodel_plan`, `remodel_set`, `remodel_start`, `direct_start` |
| Sólido, asset e impresión | `print_import`, `print_import_undo`, `print_check`, `close_start`, `split_start`, `asset_start`, `result_export` |
| Cortar para imprimir | `cut_open`, `cut_list`, `cut_get`, `cut_size`, `cut_suggest`, `cut_ring`, `cut_path`, `cut_change`, `cut_make`, `cut_look`, `cut_export`, `cut_print`, `cut_printers`, `cut_undo`, `cut_job`, `cut_delete` |
| Trabajos y vistas | `job_status`, `job_cancel`, `model_look` |
| Ajustes | `settings_get`, `settings_set` |

Phidias lleva los procedimientos de la familia que necesita su trabajo (remodelar escenarios de juegos, producir assets en Blender, preparar 3D para la web, verificar un resultado). Cuando Phidias tiene copias locales de las skills de la familia, las ofrece en las instrucciones de los agentes y
como prompts MCP. Usa `skills_list` y `skill_read` para listarlas y leerlas, `skills_refresh` para actualizar las
copias, y `skills_library` y `skills_assign` para buscar en la biblioteca o elegir qué skills guarda Phidias. El
botón **Skills** abre la página de gestión en `/api/agent/skills/page`, donde también puedes escribir una nueva.

El remodelado también ofrece `rock`: subdivisión en quads que conserva las facetas duras y los bordes abiertos
del terreno (`level` 1-4; `emboss: 0` quita el relieve pintado). Los nombres de material rock/stone/iwa/terrain
evitan suavizar la roca irregular como una figura; las decisiones guardadas tienen prioridad. En los controles
de pieza del estudio o `remodel_set`, `organic`, `rock` y `keep` admiten `thickness_mm` (0-5 mm, 0 por defecto):
cáscaras centradas con cantos en quads para las piezas abiertas. Los desplazamientos se limitan en las puntas
plegadas y las ramas reciben cantos separados. El paso que añade grosor deja intactas las piezas cerradas. Sigue
la geometría de origen y deja las piezas separadas y las intersecciones entre cáscaras tal como están.

## Arrancar

Usa Python 3.11 o posterior.

Windows:

```powershell
git clone https://github.com/Luissalet/PhidiasHoard.git
cd PhidiasHoard
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m phidias_hoard   # http://127.0.0.1:5251
```

Linux y macOS:

```sh
git clone https://github.com/Luissalet/PhidiasHoard.git
cd PhidiasHoard
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m phidias_hoard   # http://127.0.0.1:5251
```

Abre http://127.0.0.1:5251 para acceder al estudio en castellano. El lanzador muestra la dirección efectiva y deja
el navegador cerrado por defecto. Usa `--browser` para abrirlo, `--no-browser` para dejarlo cerrado y `--host` para
cambiar la dirección de escucha.

- `PHIDIAS_PORT` o `--port` selecciona el puerto preferido. Si lo ocupa otro programa, el lanzador busca un puerto
  libre salvo con `PORT_STRICT=1`.
- `PHIDIAS_DATA_DIR` o `--data-dir` mueve los datos fuera de `data/`. `PHIDIAS_ALLOWED_HOSTS` añade una lista de
  hosts admitidos separados por comas.
- Blender se detecta automáticamente. Indica su ejecutable en **Ajustes** o con `PHIDIAS_BLENDER` (también se
  admite `BLENDER`). El remodelado también puede usar el módulo `bpy` si está disponible.
- En una configuración MCP personalizada, `PHIDIAS_URL` selecciona la URL HTTP local y `PHIDIAS_TOKEN_FILE` o
  `PHIDIAS_TOKEN` proporciona la credencial de Phidias. Usa `PHIDIAS_BRIDGE_AUTOSTART=0` para impedir que el puente
  arranque la aplicación.
- Instala el extra `dev` con `.venv\Scripts\pip install ".[dev]"` para disponer de pytest. Ejecuta
  `.venv\Scripts\python -m pytest`.

Para **Relieve estimado**, selecciona en **Ajustes** una carpeta local con los [pesos de Depth Anything V2 Small](https://huggingface.co/depth-anything/Depth-Anything-V2-Small-hf).
Instala las dependencias opcionales con `.venv\Scripts\pip install ".[depth]"` o indica un Python que ya tenga Torch y Transformers.
`PHIDIAS_DEPTH_MODEL` y `PHIDIAS_DEPTH_PYTHON` dan valores por defecto cuando esos ajustes están vacíos.
La inferencia se ejecuta en el PC por CPU.

## Límites

- Los escaneos USDZ no se leen: expórtalos a GLB, OBJ o PLY. Las fotos sueltas de un objeto tampoco: hace falta una malla o una nube de puntos.
- El fondo de un hueco hondo que el escáner no vio (el interior de una jarra) se cierra donde acaban los datos.
- Para abrir FBX o `.blend` hace falta Blender. Phidias convierte la escena a GLB en segundo plano y la guarda en la
  carpeta del proyecto para poder abrirla otra vez sin convertirla. El original no se modifica.
- El relieve basado en texturas depende de lo que contenga la textura. Los colores planos quedan lisos con la
  receta `relief` y un atlas horneado sin mapas de normales puede dar menos detalle que las texturas originales.
- Un esculpido con bordes abiertos pierde al cerrarlo el detalle más fino que el tamaño de vóxel. Comprueba los soportes y la posibilidad
  de impresión en el laminador.
- El asset de juego no lleva mapa de color: usa un material gris neutro. El FBX incluye el mapa de normales. El mapa de oclusión va en
  el glTF y en un PNG.
- Las hojas y los árboles en plano se mantienen como láminas, con grosor si está activado.

## Estructura del proyecto

| Ruta | Contenido |
| --- | --- |
| `phidias_hoard/engine/` | Relieve, esculpido, refinado, bloque de suelo, sólido cerrado, corte, asset de juego y exportación STL/3MF |
| `phidias_hoard/cut/` | Cortar figuras: sólido, secciones, propuestas, uniones, camas y hoja de montaje |
| `phidias_hoard/scan/` | Lectura de escaneos, pasos de limpieza, escala y su página |
| `phidias_hoard/remodel/` | Detección de piezas y reconstrucción en quads con Blender |
| `phidias_hoard/api/`, `phidias_hoard/agent_tools.py`, `phidias_hoard/static/` | API web, herramientas de agente e interfaz |
| `phidias_hoard/hoard_link/` | Código compartido de la familia Hoard |
| `mcp_server.py`, `faustus-plugin.json` | Puente MCP y manifiesto del plugin |
| `tests/` | Pruebas |
| `data/` | Proyectos, resultados y token de MCP |

## Licencia

MIT, ver `LICENSE`. Los avisos de terceros están en `THIRD_PARTY_NOTICES.md`.

La sonda de solo lectura `phidias_link_health` admite una llamada HTTP autenticada sin argumentos y devuelve el ID y el estado de la app sin consultar proyectos ni motores de renderizado.
