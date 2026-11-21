# Phidias's Hoard

Estudio de esculpido que convierte escenarios low-poly de juegos en modelos de alta resolución para imprimir en 3D. [English](README.md)

![Phidias's Hoard](app-icon.png)

## Qué es

Estudio de esculpido de la familia Hoard. Abre escenarios low-poly sacados de juegos y los convierte en un modelo de
alta resolución para imprimir en 3D: el relieve que el juego solo dibuja en sus texturas (grietas, juntas entre
bloques, escalones, las líneas de una columna, tejas) se talla en la malla, al tamaño al que vas a imprimir y en
milímetros.

## Qué hace

- **Remodelado** (la forma principal de trabajar): el modelo del juego se despieza y cada pieza se construye de nuevo
  en Blender con operaciones de modelado, en quads limpios, usando el original solo como referencia de medidas y
  posiciones. Los tejados a cuatro aguas llevan tejas de medio punto de verdad, limatesas, faldón cóncavo y aleros
  levantados; los cuerpos llevan pilares, vigas y un panel rehundido, celosía o puerta en cada vano; las piezas
  torneadas (agujas, columnas) se tornean con el perfil de la propia pieza; losas y peanas siguen su perfil con
  biseles; las vigas y limatesas siguen su propia línea, recta o curva; las escaleras llevan peldaños; lo demás se
  conserva como la pieza original limpiada a quads. Las piezas torneadas salen redondas, como prisma con los lados
  que tiene la pieza (un anillo hexagonal sigue siendo hexagonal) o como anillo con su hueco. Un tejado con los aleros
  curvos en el modelo del juego se reconstruye con esa curva, medida, y entero aunque el juego no traiga los lados
  que no se ven; un tejado con algo más que cuatro faldones (una plataforma, una trampilla) conserva su forma y recibe
  las tejas a lo largo de sus faldones. Las piezas conservadas y esos tejados completan los lados exteriores planos
  cuyo borde abarca toda la pieza. Lo que dibujan las texturas (paneles, marcos, bandas, juntas) se modela en
  las caras: cada quad pasa a ser una retícula que sigue los téxeles donde cambia la altura, con escalones hacia
  fuera y hacia dentro; en triángulos y en texturas giradas sobre la cara entra con una retícula fina de quads
  (coronas, ménsulas, ornamentos). Las figuras que el juego hizo con facetas planas (estatuas, animales) se
  redondean en una superficie suave de quads pequeños que lleva lo que dibuja su textura: plumas, ojos, pliegues. A
  cada pieza solo se le ofrecen los constructores en los que su forma encaja de verdad, así
  que un terreno en pendiente nunca acaba convertido en bloque ni en tejado. El modelo de visión de la familia puede
  elegir qué es cada tipo y sus parámetros, mirar el resultado junto al original y corregirlo («Remodelar con IA»). Las piezas
  con la misma forma son un tipo: eliges qué es cada tipo y sus parámetros (tejas por lado, vanos, barrotes,
  segmentos). Si la textura tiene una repetición clara, Phidias propone el recuento de tejas, vanos y barrotes a
  partir de su mapeado en la pieza. El resultado es un `.blend` con un objeto por pieza y biseles vivos, y un OBJ
  en quads. La vista 3D y las imágenes dibujan las aristas de la malla.
- **Biblioteca**: dile en qué carpetas guardas los modelos. Lista cada OBJ (con su MTL y texturas), Collada (`.dae`),
  GLB, glTF, FBX y `.blend` que encuentra, también dentro de zips, agrupados por carpeta. Un escenario que viene en varios formatos
  aparece una vez, en el más completo.
- **Proyecto**: al abrir un modelo lee su geometría y sus materiales y propone una receta para cada material. Los
  zips se descomprimen dentro del proyecto; lo demás se lee donde está.
- **Recetas por material**
  - *Mapa de normales*: cuando el juego lo trae, el relieve se integra a partir de él sobre la propia malla, así que
    funciona igual con texturas en mosaico, mitades en espejo y atlas horneados.
  - *Relieve*: se talla lo que la textura dibuja más oscuro que lo que lo rodea (juntas, grietas, estrías) y sus
    zonas claras y oscuras se convierten en bultos suaves. Las texturas pixel art de 8 a 128 píxeles se amplían antes,
    para que una línea de un píxel sea una ranura con paredes inclinadas. Los atlas horneados se leen isla a isla.
  - *Relieve estimado* (`depth`): estima relieve relativo a partir del color con un modelo Depth Anything V2 local.
    Procesa cada isla del atlas por separado y usa la profundidad del material para ajustar la amplitud.
  - *Solo líneas*, *liso* (agua, cristal, colores planos) y *quitar* (planos de sombra, llamas, brillos).
  - *Escalones*: una rampa cuya textura dibuja escalones pasa a tener escalones de verdad, con huellas planas y
    contrahuellas, tantos como dibuja la textura (o el número que le des).
  - *Recortar por transparencia*: vallas, barandillas, hojas y árboles en plano pierden lo que la textura deja
    transparente y el resto recibe grosor para que se pueda imprimir.
  - Profundidad en milímetros, inversión y suavizado por material. Una imagen enseña la textura, el mapa de normales
    y el mapa de alturas que tallaría cada receta antes de esculpir.
- **Detalle añadido**: además de su receta, un material puede recibir detalle esculpido que su textura no trae, puesto
  a tamaño real en milímetros sean como sean sus UV: roca, grietas, adoquines, ladrillo, tablas, tejas, corteza, ondas
  y estrías de columna, madera tallada, escamas y musgo. Las estrías siguen el fuste y las tejas siguen la pendiente.
- **Dirigido por el modelo**: un botón deja el esculpido en manos del modelo con visión de la familia. Mira cada
  material y dice qué es, elige receta, profundidad, recortes y detalle añadido, y compara cada prueba con el
  original y con la prueba anterior. Puede pedir primeros planos de un material o una zona antes de decidir
  si rehace el esculpido. Puedes decirle con palabras lo que quieres. Lo que decidió y por qué queda guardado en el proyecto.
- **Esculpido** (la otra forma: desplazamiento sobre una malla densa de triángulos): la malla se refina solo donde el relieve lo pide, hasta el detalle más fino que le indiques (0,2 a
  0,3 mm para filamento, 0,1 mm para resina), dentro de un presupuesto de triángulos; si el detalle no cabe, se
  reparte por igual y te lo dice. Los triángulos vecinos siempre se cortan de acuerdo, así que la superficie nunca
  se abre.
  **Cancelar trabajo** en la barra de progreso detiene el esculpido o la dirección en el siguiente punto de
  control. Phidias conserva el último esculpido terminado.
- **Suelo macizo**: las caras que miran hacia arriba sin nada debajo se cierran en un bloque macizo hasta una base,
  para que el terreno se imprima sin soportes por debajo. En la peana rectangular o redonda puedes grabar un
  nombre y abrir un alojamiento circular para la figura con el diámetro y la profundidad que indiques en
  milímetros. El grabado y el alojamiento requieren Blender.
- **Sólido cerrado**: un botón funde todo en un único sólido estanco con Blender en segundo plano (grosor para las
  láminas sueltas y remallado por vóxeles) y comprueba que no queda ningún borde abierto. Rellena las cavidades
  selladas que quedan tras el remallado y conserva los pasos abiertos al exterior. Desmarca **Rellenar cavidades al
  cerrar** para conservar el remallado original.
- **Vista 3D e imágenes**: original, esculpido y sólido cerrado en el navegador; imágenes sombreadas a partir de la
  propia geometría, desde cualquier ángulo, ampliadas sobre un punto o junto al original.
- **STL** en milímetros con la base en z = 0, descargado o guardado en una carpeta `Phidias` junto al modelo de origen.
- **Asset de juego**: pasa el resultado de alta resolución (el sólido cerrado si existe, si no el esculpido) a una
  malla ligera para un motor de juego, con Blender en segundo plano. Retopología con QuadriFlow (quads limpios; colapso
  de aristas cuando no puede, o si lo eliges), UV automáticas y un mapa de normales en espacio tangente y un mapa de
  oclusión ambiental horneados desde la malla alta. Escribe glTF (`.glb`, con los dos mapas dentro) y FBX en metros
  con la base en el suelo, y los mapas también en PNG. Eliges las caras, la resolución de los mapas, las muestras
  de oclusión y el tamaño.
- **Archivos de impresión**: importa una revisión de la pose con su escala de impresión y su peana sólida, y comprueba la topología del 3MF exportado. Exporta el esculpido a 3MF con sus materiales. Parte un sólido cerrado por un plano
  X, Y o Z y añade encajes con la holgura que indiques. Descarga los dos STL o un 3MF con las piezas separadas.

## Conexión con Faustus y Hoard Hub

`faustus-plugin.json` (id `phidias`) registra la app como plugin de Faustus: Hoard Hub la arranca bajo demanda en el puerto 5251 y comprueba `/api/health`. Las mismas operaciones que usan los botones están al alcance de los asistentes por MCP (`mcp_server.py`, stdio), con imágenes de los materiales y de los modelos para que puedan juzgar el relieve que piden. Herramientas por grupo:

Para los relevos de impresión, `print_import` acepta un ID de pieza o la ruta al GLB local, con su SHA-256. El puesto lee los IDs con su propia credencial registrada en el Hub de la orden (`HOARD_HUB_URL`).

| Grupo | Herramientas |
| --- | --- |
| Biblioteca y proyectos | `status`, `library_scan`, `project_list`, `project_create`, `project_get`, `project_set`, `project_delete` |
| Materiales | `material_look`, `material_set` |
| Esculpido y remodelado | `sculpt_start`, `remodel_plan`, `remodel_set`, `remodel_start`, `direct_start` |
| Sólido, asset e impresión | `print_import`, `print_import_undo`, `close_start`, `split_start`, `asset_start`, `result_export` |
| Trabajos y vistas | `job_status`, `job_cancel`, `model_look` |
| Ajustes | `settings_get`, `settings_set` |

Phidias también coge de la biblioteca de skills de la familia los procedimientos que necesita su trabajo (remodelar escenarios de juegos, producir assets en Blender, preparar 3D para la web, verificar un resultado) y se los da a los agentes que se conectan: aparecen en lo que el agente lee al conectarse, se leen con `skills_list` y `skill_read`, y se ofrecen como prompts. Son copias guardadas con la app. El botón **Skills** abre la página donde se eligen, se busca en la biblioteca, se añaden o quitan y se escribe una nueva.

El remodelado también ofrece `rock`: subdivisión en quads que conserva las facetas duras y los bordes abiertos
del terreno (`level` 1-4; `emboss: 0` quita el relieve pintado). Los nombres de material rock/stone/iwa/terrain
evitan suavizar la roca irregular como una figura; las decisiones guardadas tienen prioridad. En los controles
de pieza del estudio o `remodel_set`, `organic`, `rock` y `keep` admiten `thickness_mm` (0-5 mm, 0 por defecto):
cáscaras centradas con cantos en quads para las piezas abiertas. Los desplazamientos se limitan en las puntas
plegadas; las ramas reciben cantos separados y las piezas cerradas conservan su geometría. Se conserva la forma
original; no crea un flujo de aristas nuevo, no funde las piezas ni resuelve las intersecciones entre cáscaras.

## Arrancar

```
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python -m phidias_hoard
```

Escucha en http://127.0.0.1:5251. Los datos están en `data/` (`PHIDIAS_DATA_DIR` para moverlos). Blender se encuentra
solo (o se indica su ruta en Ajustes). Pruebas: `python -m pytest`.

Para **Relieve estimado**, selecciona en Ajustes una carpeta local con los [pesos de Depth Anything V2 Small](https://huggingface.co/depth-anything/Depth-Anything-V2-Small-hf).
Instala las dependencias opcionales con `pip install ".[depth]"` o indica un Python que ya tenga Torch y Transformers.
La inferencia se ejecuta en el PC por CPU.

## Límites

- Para abrir FBX o `.blend` hace falta Blender. Phidias convierte la escena a GLB en segundo plano y la guarda en la
  carpeta del proyecto para poder abrirla otra vez sin convertirla. El original no se modifica.
- El relieve sale de lo que contienen las texturas. Un color plano no da nada, y un atlas horneado sin mapas de
  normales da menos que las texturas originales del juego.
- El sólido cerrado pierde el detalle más fino que su tamaño de vóxel.
- Las hojas y los árboles en plano siguen siendo láminas con grosor: no se convierten en volúmenes.

## Estructura del proyecto

| Ruta | Contenido |
| --- | --- |
| `phidias_hoard/engine/` | Relieve, esculpido, refinado, bloque de suelo, sólido cerrado, corte, asset de juego y exportación STL/3MF |
| `phidias_hoard/remodel/` | Detección de piezas y reconstrucción en quads con Blender |
| `phidias_hoard/api/`, `static/` | API web, herramientas de agente e interfaz |
| `phidias_hoard/hoard_link/` | Código compartido de la familia Hoard |
| `mcp_server.py`, `faustus-plugin.json` | Puente MCP y manifiesto del plugin |
| `tests/` | Pruebas |
| `data/` | Proyectos, resultados y token de MCP |

## Licencia

MIT, ver `LICENSE`. Los avisos de terceros están en `THIRD_PARTY_NOTICES.md`.
