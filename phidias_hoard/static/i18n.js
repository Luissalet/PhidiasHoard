const requested = new URLSearchParams(location.search).get('lang') || navigator.language;
export const lang = /^en\b/i.test(requested) ? 'en' : 'es';

const english = {
  'Ajustes': 'Settings',
  'Biblioteca': 'Library',
  'Proyectos': 'Projects',
  'Crear variante': 'Create variant',
  'Creando variante…': 'Creating variant…',
  'Proyecto de origen': 'Source project',
  '${name} (variante)': '${name} (variant)',
  'Variante creada': 'Variant created',
  'Comparar': 'Compare',
  'Comparar mallas': 'Compare meshes',
  'Proyecto para comparar': 'Project to compare',
  'Vista para comparar': 'View to compare',
  'Comparando…': 'Comparing…',
  'Dos mallas a la misma escala': 'Two meshes at the same scale',
  'Diferencia X × Y × Z: ${dimensions}': 'X × Y × Z difference: ${dimensions}',
  'Materiales con cambios (${n})': 'Materials with changes (${n})',
  'No se pudo comparar la malla.': 'The mesh could not be compared.',
  'No se pudo dibujar la comparación.': 'The comparison could not be drawn.',
  'Inspeccionar malla': 'Inspect mesh',
  'Midiendo la malla…': 'Measuring the mesh…',
  'Dimensiones X × Y × Z': 'X × Y × Z dimensions',
  'Vértices': 'Vertices',
  'Triángulos': 'Triangles',
  'Bordes abiertos': 'Boundary edges',
  'Aristas con más de dos caras': 'Edges with more than two faces',
  'Conflictos de orientación': 'Winding conflicts',
  'Triángulos degenerados': 'Degenerate triangles',
  'Comprueba también los apoyos y las paredes finas en el laminador.': 'Check supports and thin walls in the slicer as well.',
  'No se pudo medir la malla.': 'The mesh could not be measured.',
  'Modelos y proyectos': 'Models and projects',
  'Buscar un escenario': 'Search the model library',
  'Buscar en la biblioteca': 'Search the library',
  'Releer': 'Refresh',
  'Volver a leer las carpetas': 'Rescan the folders',
  'Elegir carpetas': 'Choose folders',
  'Todavía no hay ninguna carpeta de modelos.': 'No model folders yet.',
  'Abre un escenario de la biblioteca para empezar.': 'Open a model from the library to get started.',
  'No se pudo leer la biblioteca.': 'The library could not be loaded.',
  'No se pudieron cargar los proyectos.': 'The projects could not be loaded.',
  'Estudio': 'Studio',
  'Qué se ve': 'Current view',
  'Original': 'Original',
  'Remodelado': 'Remodelled',
  'Esculpido': 'Sculpted',
  'Sólido cerrado': 'Closed solid',
  'Asset de juego': 'Game asset',
  'Malla': 'Wireframe',
  'Remodelar': 'Remodel',
  'Remodelar con IA': 'Remodel with AI',
  'Esculpir con IA': 'Sculpt with AI',
  'Esculpir': 'Sculpt',
  'Cerrar malla': 'Close mesh',
  'Preparar asset': 'Prepare asset',
  'Descargar STL': 'Download STL',
  'Descargar OBJ': 'Download OBJ',
  'Descargar .blend': 'Download .blend',
  'Guardar junto al modelo': 'Save beside source',
  'Cargando la malla…': 'Loading mesh…',
  'Cancelar trabajo': 'Cancel job',
  'Relacionado': 'Related',
  'Publicar en la memoria central': 'Publish to central memory',
  'Publicando…': 'Publishing…',
  'Publicados: ${n}': 'Published: ${n}',
  'Pendientes de enviar: ${n}': 'Queued: ${n}',
  'Con error: ${n}': 'Failed: ${n}',
  'No se pudo publicar el proyecto.': 'The project could not be published.',
  'Relacionado (${n})': 'Related (${n})',
  'Copiar dirección': 'Copy address',
  'Copiar dirección del resultado': 'Copy result address',
  'Dirección copiada': 'Address copied',
  'Dirección de la familia': 'Family address',
  'Abierto desde la familia: ${title}': 'Opened from the family: ${title}',
  'El destino no está disponible.': 'The destination is unavailable.',
  'Este elemento ya no está': 'This item is no longer available',
  'No se pudo abrir el elemento.': 'The item could not be opened.',
  'Volver a la biblioteca': 'Back to the library',
  'Ver proyectos': 'Show projects',
  'Reintentar': 'Retry',
  'Impresión': 'Printing',
  'Lado mayor (mm)': 'Longest side (mm)',
  'Detalle más fino (mm)': 'Finest detail (mm)',
  'Presupuesto de triángulos': 'Triangle budget',
  'Suelo macizo hasta la base': 'Solid ground down to the base',
  'Grosor bajo el suelo (mm)': 'Thickness below ground (mm)',
  'Peana': 'Plinth',
  'Sin peana': 'No plinth',
  'Rectangular': 'Rectangular',
  'Redonda': 'Round',
  'Nombre grabado': 'Engraved name',
  'Diámetro del alojamiento (mm)': 'Socket diameter (mm)',
  'Profundidad del alojamiento (mm)': 'Socket depth (mm)',
  'Rellenar cavidades al cerrar': 'Fill cavities when closing',
  'Piezas': 'Parts',
  'Partir sólido': 'Split solid',
  '3MF con materiales': '3MF with materials',
  '3MF de las piezas': 'Parts as 3MF',
  'Materiales': 'Materials',
  'Dirección del modelo': 'Model direction',
  'Receta para todos…': 'Recipe for all…',
  'Profundidad para todos (mm)': 'Depth for all (mm)',
  'Cancelar': 'Cancel',
  'Cerrar': 'Close',
  'Aceptar': 'OK',
  'Borrar': 'Delete',
  'sin esculpir': 'not sculpted',
  'esculpido': 'sculpted',
  'cerrado': 'closed',
  '${n} triángulos en la vista': '${n} triangles in view',
};

export function t(text, values = {}) {
  const label = lang === 'en' && Object.hasOwn(english, text) ? english[text] : text;
  return String(label ?? '').replace(/\$\{(\w+)\}/g, (original, key) => values[key] ?? original);
}

export function translateStatic() {
  document.documentElement.lang = lang;
  if (lang === 'es') return;
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT, {
    acceptNode: (node) => node.parentElement.closest('script, style') ? NodeFilter.FILTER_REJECT : NodeFilter.FILTER_ACCEPT,
  });
  while (walker.nextNode()) {
    const node = walker.currentNode;
    const text = node.nodeValue.trim();
    if (text) node.nodeValue = node.nodeValue.replace(text, t(text));
  }
  for (const attr of ['title', 'placeholder', 'aria-label']) {
    for (const element of document.querySelectorAll(`[${attr}]`)) {
      element.setAttribute(attr, t(element.getAttribute(attr)));
    }
  }
}
