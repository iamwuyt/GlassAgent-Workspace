// OS capability helpers (Windows 10 vs Windows 11) — values come from the Electron main process.
let cached;

export function getSystemInfo() {
  if (cached !== undefined) return cached;
  try {
    cached = window.glassElectron?.getSystemInfo?.() || null;
  } catch (_) {
    cached = null;
  }
  return cached;
}

// Glass looks that show the desktop through the window need the Windows 11 (22H2+) Mica/Acrylic
// backdrop. Without it (Windows 10) text would sit on the raw wallpaper, so they are hidden there.
export const SEE_THROUGH_MATERIALS = ['acrylic', 'crystal', 'frosted'];

export function supportsSeeThroughGlass() {
  const info = getSystemInfo();
  if (!info) return true; // browser preview / dev tools: nothing to gate
  return Boolean(info.supportsMaterial);
}

export function effectiveMaterial(material) {
  const mat = material || 'video';
  if (SEE_THROUGH_MATERIALS.includes(mat) && !supportsSeeThroughGlass()) return 'video';
  return mat;
}
