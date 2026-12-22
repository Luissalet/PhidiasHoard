// The words of the cutting page, in Spanish and in English.
import { lang } from '/i18n.js';

const es = {
  title: 'Cortar para imprimir', sculpt: 'Esculpir', cut: 'Cortar', figures: 'Figuras', open: 'Abrir figura', fromProject: 'De un proyecto',
  back: 'Volver', undo: 'Deshacer', redo: 'Rehacer', export: 'Exportar', make: 'Cortar', remake: 'Volver a cortar', made: 'Cortada', rename: 'Cambiar el nombre',
  look: 'Mirar', ring: 'Anillo', line: 'Línea', figure: 'Figura', parts: 'Piezas', beds: 'Camas', opened: 'Abrir', bed: 'Cama ${n}', allBeds: 'Todas',
  front: 'Frente', side: 'Lado', top: 'Arriba', iso: 'En ángulo', fit: 'Encajar',
  ringHint: 'Pasa por un brazo, un cuello o una cola y pulsa: el corte se coloca en lo más fino. Con Mayús, justo ahí.',
  lineHint: 'Pulsa varios puntos alrededor. La línea sigue los pliegues que encuentra. Intro la cierra, Retroceso quita el último.',
  lineSnap: 'Seguir pliegues', lineClose: 'Cerrar y cortar por aquí', lineClear: 'Empezar otra vez', lineShort: 'Faltan puntos: con tres alrededor basta.', pathing: 'Trazando la línea',
  cuts: 'Cortes', print: 'Impresión', suggest: 'Buscar por dónde', suggestAgain: 'Buscar más sitios',
  none: 'Sin cortes', noneText: 'Phidias busca cuellos, muñecas, colas y lo que no cabe en la cama, y dice cuánto soporte quita cada corte.',
  neck: 'Estrechamiento', root: 'Nacimiento', bedCut: 'Por la cama', mine: 'Corte propio', seam: 'Línea',
  saves: 'quita ${v}', held: 'Sigue unida', miss: 'No toca', tight: 'Mira', off: 'Apagado',
  joint: 'Unión', auto: 'La que quepa', peg: 'Espiga', dowel: 'Pasador suelto', magnet: 'Imán', pin: 'Filamento de 1,75', ball: 'Rótula', noJoint: 'Pegamento',
  shape: 'Forma', shapeAuto: 'Según el sitio', round: 'Redonda', d: 'En D', square: 'Cuadrada', hex: 'Hexagonal',
  width: 'Ancho (mm)', widthBall: 'Bola (mm)', widthMagnet: 'Diámetro (mm)', height: 'Alto (mm)', depth: 'Fondo (mm)', count: 'Cuántas', autoValue: 'Automático',
  male: 'La espiga sale de', maleBall: 'La bola sale de', sideAuto: 'La pieza mayor', sideA: 'Detrás del corte', sideB: 'Delante del corte',
  move: 'Mover (mm)', tilt: 'Inclinar', turn: 'Ladear', thinnest: 'Llevar a lo más fino', scope: 'Corta', limb: 'Solo este miembro', through: 'Toda la figura', gapField: 'Aire (mm)',
  flatness: 'Alisar la cara', remove: 'Quitar corte', section: 'Sección', room: 'Caben ${v} mm de ancho',
  printer: 'Cama', printers: 'Impresoras', usual: 'Medidas habituales', custom: 'Otra medida', clearance: 'Holgura (mm)', clearanceHint: '0,10 para resina; de 0,15 a 0,25 para filamento.',
  marks: 'Números en las caras', material: 'Material', wall: 'Pared mínima (mm)', bedSize: 'Ancho, fondo, alto',
  part: 'Pieza', size: 'Medidas', weight: 'Peso', support: 'Soporte', inBed: 'Cama', noParts: 'Todavía no está cortada', noPartsText: 'Elige los cortes y pulsa Cortar.', download: 'Descargar', tooBig: 'No cabe',
  stale: 'Los cortes han cambiado desde que se cortó.', zip: 'Todo en un ZIP', perBed: 'Cama ${n} en 3MF', sheet: 'Hoja de montaje', folder: 'Guardar en una carpeta', queue: 'Mandar a la cola de impresión',
  queued: '${n} camas en la cola de impresión', queued1: '1 cama en la cola de impresión', saved: 'Guardado en ${folder}', folderAsk: 'Carpeta', folderDefault: 'Junto al fichero original', save: 'Guardar', cancel: 'Cancelar',
  empty: 'Ninguna figura abierta', emptyText: 'Suelta aquí un STL, 3MF, OBJ, PLY o GLB, o ábrelo.', drop: 'Soltar para abrirla',
  notReady: 'Falta manifold3d, el componente que corta sólidos. Instálalo en el entorno de Phidias: pip install manifold3d',
  size0: 'Tamaño', sizeKeep: 'El del fichero', sizeAsk: 'Lado mayor (mm)', up: 'Hacia arriba', upZ: 'Eje Z', upY: 'Eje Y', openAs: 'Abrir «${name}»', openIt: 'Abrir', noProjects: 'Ningún proyecto tiene todavía un resultado que cortar.', projectAsk: 'Proyecto',
  delete: 'Eliminar', deleteAsk: '¿Eliminar «${name}»?', deleteText: 'Se pierden sus cortes y sus piezas. El fichero original y lo exportado se quedan.', deleted: 'Eliminada',
  stop: 'Parar', stopped: 'Parado', failed: 'No se ha podido: ${why}', opening: 'Abriendo la figura', suggesting: 'Buscando por dónde', making: 'Cortando',
  status1: '${parts} en ${beds}, ${g} g', statusSupport: 'Soporte: de ${a} a ${b}', statusFigure: '${x} × ${y} × ${z} mm, ${v}', piece1: '1 pieza', pieces: '${n} piezas', bed1: '1 cama', bedsN: '${n} camas', pins1: '1 pasador', pins: '${n} pasadores',
  added: 'Corte ${n}: separa el ${share} %', addedJoined: 'Corte ${n}. Ahí la figura sigue unida por otro lado: hace falta otro corte', found: '${n} sitios, ${on} encendidos', found0: 'No hay ningún sitio mejor que la figura entera', removed: 'Corte quitado', view3d: 'Vista 3D de la figura',
  no3d: 'Este navegador no puede mostrar la vista 3D.', noTouch: 'Ahí no hay figura.', dowelName: 'Pasador', settings: 'Ajustes', files: 'Descargar STL', files3: 'Descargar 3MF', number: 'Corte ${n}', groupNote: 'Va con otros: solo se separa si se cortan juntos.',
};

const en = {
  title: 'Cut for printing', sculpt: 'Sculpt', cut: 'Cut', figures: 'Figures', open: 'Open a figure', fromProject: 'From a project',
  back: 'Back', undo: 'Undo', redo: 'Redo', export: 'Export', make: 'Cut', remake: 'Cut again', made: 'Cut', rename: 'Rename',
  look: 'Look', ring: 'Ring', line: 'Line', figure: 'Figure', parts: 'Parts', beds: 'Beds', opened: 'Open', bed: 'Bed ${n}', allBeds: 'All',
  front: 'Front', side: 'Side', top: 'Top', iso: 'Angle', fit: 'Fit',
  ringHint: 'Move over an arm, a neck or a tail and click: the cut goes to the thinnest place. With Shift, exactly there.',
  lineHint: 'Click several points around. The line follows the creases it finds. Enter closes it, Backspace removes the last one.',
  lineSnap: 'Follow creases', lineClose: 'Close and cut here', lineClear: 'Start again', lineShort: 'More points needed: three around are enough.', pathing: 'Drawing the line',
  cuts: 'Cuts', print: 'Printing', suggest: 'Find where to cut', suggestAgain: 'Find more places',
  none: 'No cuts', noneText: 'Phidias looks for necks, wrists, tails and whatever does not fit the bed, and says how much support each cut removes.',
  neck: 'Narrowing', root: 'Root of a limb', bedCut: 'For the bed', mine: 'Own cut', seam: 'Line',
  saves: 'removes ${v}', held: 'Still joined', miss: 'Misses', tight: 'Check', off: 'Off',
  joint: 'Joint', auto: 'Whatever fits', peg: 'Peg', dowel: 'Loose dowel', magnet: 'Magnet', pin: '1.75 filament', ball: 'Ball joint', noJoint: 'Glue',
  shape: 'Shape', shapeAuto: 'By the place', round: 'Round', d: 'D-shaped', square: 'Square', hex: 'Hexagonal',
  width: 'Width (mm)', widthBall: 'Ball (mm)', widthMagnet: 'Diameter (mm)', height: 'Height (mm)', depth: 'Depth (mm)', count: 'How many', autoValue: 'Automatic',
  male: 'The peg grows from', maleBall: 'The ball grows from', sideAuto: 'The larger part', sideA: 'Behind the cut', sideB: 'In front of the cut',
  move: 'Move (mm)', tilt: 'Tilt', turn: 'Lean', thinnest: 'Take to the thinnest place', scope: 'Cuts', limb: 'Only this limb', through: 'The whole figure', gapField: 'Gap (mm)',
  flatness: 'Flatten the face', remove: 'Remove cut', section: 'Section', room: 'Room for ${v} mm across',
  printer: 'Bed', printers: 'Printers', usual: 'Usual sizes', custom: 'Another size', clearance: 'Clearance (mm)', clearanceHint: '0.10 for resin; 0.15 to 0.25 for filament.',
  marks: 'Numbers on the faces', material: 'Material', wall: 'Thinnest wall (mm)', bedSize: 'Width, depth, height',
  part: 'Part', size: 'Size', weight: 'Weight', support: 'Support', inBed: 'Bed', noParts: 'Not cut yet', noPartsText: 'Choose the cuts and press Cut.', download: 'Download', tooBig: 'Too big',
  stale: 'The cuts have changed since it was cut.', zip: 'Everything in a ZIP', perBed: 'Bed ${n} as 3MF', sheet: 'Assembly page', folder: 'Save to a folder', queue: 'Send to the print queue',
  queued: '${n} beds in the print queue', queued1: '1 bed in the print queue', saved: 'Saved in ${folder}', folderAsk: 'Folder', folderDefault: 'Next to the original file', save: 'Save', cancel: 'Cancel',
  empty: 'No figure open', emptyText: 'Drop an STL, 3MF, OBJ, PLY or GLB here, or open one.', drop: 'Drop to open it',
  notReady: 'manifold3d is missing, the component that cuts solids. Install it in the Phidias environment: pip install manifold3d',
  size0: 'Size', sizeKeep: 'As in the file', sizeAsk: 'Longest side (mm)', up: 'Up', upZ: 'Z axis', upY: 'Y axis', openAs: 'Open “${name}”', openIt: 'Open', noProjects: 'No project has a result to cut yet.', projectAsk: 'Project',
  delete: 'Delete', deleteAsk: 'Delete “${name}”?', deleteText: 'Its cuts and its parts are lost. The original file and what was exported stay.', deleted: 'Deleted',
  stop: 'Stop', stopped: 'Stopped', failed: 'It could not be done: ${why}', opening: 'Opening the figure', suggesting: 'Finding where to cut', making: 'Cutting',
  status1: '${parts} on ${beds}, ${g} g', statusSupport: 'Support: from ${a} to ${b}', statusFigure: '${x} × ${y} × ${z} mm, ${v}', piece1: '1 part', pieces: '${n} parts', bed1: '1 bed', bedsN: '${n} beds', pins1: '1 dowel', pins: '${n} dowels',
  added: 'Cut ${n}: takes off ${share} %', addedJoined: 'Cut ${n}. The figure is still joined elsewhere there: one more cut is needed', found: '${n} places, ${on} on', found0: 'No place is better than the whole figure', removed: 'Cut removed', view3d: '3D view of the figure',
  no3d: 'This browser cannot show the 3D view.', noTouch: 'There is no figure there.', dowelName: 'Dowel', settings: 'Settings', files: 'Download STL', files3: 'Download 3MF', number: 'Cut ${n}', groupNote: 'It goes with others: it only comes off when they are all cut.',
};

const stages = {
  'en cola': 'waiting', empezando: 'starting', 'leyendo la malla': 'reading the mesh', 'haciendo un sólido': 'making one solid', 'preparando la vista': 'preparing the view',
  'buscando por dónde': 'finding where to cut', 'mirando qué ahorra cada uno': 'measuring what each one saves', 'ajustando a la cama': 'fitting the bed', cortando: 'cutting', 'poniendo las uniones': 'placing the joints',
  'comprobando que encajan': 'checking that they fit', 'cómo se imprime cada una': 'how each one prints', 'repartiendo en camas': 'sharing out in beds', 'guardando las piezas': 'saving the parts', hecho: 'done',
};

export const words = lang === 'en' ? en : es;
export function tr(key, values = {}) {
  return (words[key] ?? key).replace(/\$\{(\w+)\}/g, (_, k) => values[k] ?? '');
}
export const stage = (text) => (lang === 'en' ? stages[text] || text : text);
const locale = lang === 'en' ? 'en-GB' : 'es-ES';
export const num = (v, digits = 0) => new Intl.NumberFormat(locale, { maximumFractionDigits: digits, minimumFractionDigits: 0 }).format(v);
export const volume = (mm3) => (mm3 >= 1000 ? `${num(mm3 / 1000, mm3 >= 10000 ? 0 : 1)} cm³` : `${num(mm3)} mm³`);
export { lang };
