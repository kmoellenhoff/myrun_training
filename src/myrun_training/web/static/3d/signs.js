// Wegweiser-Schild an einer Kreuzung des Wegenetzes (H11): Ortsname des Knotens und je ausgehender Kante Richtung,
// Ziel und Länge. Schrift auf unbeleuchtetem Material (gut lesbar bei Gegenlicht). Reine Anzeige.
import { THREE } from './engine.js';

const ARROWS = { links: '←', geradeaus: '↑', rechts: '→' };
const fmtNum = (v) => String(Math.round(v * 10) / 10).replace('.', ',');
export const fmtLength = (m) => (m >= 1000 ? `${fmtNum(m / 1000)} km` : `${Math.round(m / 10) * 10} m`);

// title: Ortsname des Knotens; rows: [{ direction, name, length_m }] ; th: Farben (sign, signText) aus theme.js
export function createSignpost({ title, rows, th }) {
  const group = new THREE.Group();
  // C2: Knoten auf offenem Wasser (Anzeigekanten der Überfahrt, Knotenname „Offenes Wasser“) bekommen kein Schild: nichts im Meer
  if (title === 'Offenes Wasser') return group;
  const W = 768, rowH = 74, titleH = 92, H = titleH + rows.length * rowH + 22;
  const cv = document.createElement('canvas'); cv.width = W; cv.height = H;
  const c = cv.getContext('2d');
  c.fillStyle = th.sign; c.fillRect(0, 0, W, H);
  c.strokeStyle = th.signText; c.lineWidth = 8; c.strokeRect(10, 10, W - 20, H - 20);
  c.fillStyle = th.signText; c.textBaseline = 'middle';
  c.font = '700 46px system-ui, "DejaVu Sans", sans-serif'; c.textAlign = 'center';
  c.fillText(title, W / 2, titleH / 2 + 8, W - 60);
  c.fillRect(40, titleH - 6, W - 80, 4);
  rows.forEach((r, i) => {
    const y = titleH + 12 + i * rowH + rowH / 2;
    c.textAlign = 'left'; c.font = '700 48px system-ui, "DejaVu Sans", sans-serif';
    c.fillText(ARROWS[r.direction] || '↑', 36, y, 70);
    c.font = '600 38px system-ui, "DejaVu Sans", sans-serif';
    c.fillText(r.name, 106, y, W - 106 - 190);
    c.textAlign = 'right'; c.fillText(fmtLength(r.length_m), W - 36, y, 170);
  });
  const tex = new THREE.CanvasTexture(cv);
  tex.colorSpace = THREE.SRGBColorSpace; tex.anisotropy = 4;
  const bw = 4.4, bh = bw * H / W;
  const boardGeometry = new THREE.PlaneGeometry(bw, bh);
  const board = new THREE.Mesh(boardGeometry, new THREE.MeshBasicMaterial({ map: tex, side: THREE.FrontSide }));
  const back = new THREE.Mesh(boardGeometry, new THREE.MeshBasicMaterial({ color: th.sign, side: THREE.BackSide }));
  const postH = 2.6 + bh;
  board.position.set(0, postH - bh / 2 - 0.15, 0.09);
  back.position.copy(board.position);
  const post = new THREE.Mesh(new THREE.BoxGeometry(0.16, postH, 0.16), new THREE.MeshBasicMaterial({ color: 0x6b432c }));
  post.position.y = postH / 2;
  group.add(post, board, back);
  group.userData.boardHeight = postH;
  return group;
}
