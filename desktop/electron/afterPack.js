// Gắn icon + thông tin phiên bản cho GlassAgent.exe sau khi đóng gói.
// Dùng rcedit (npm) thay cho signAndEditExecutable=true của electron-builder, vì tuỳ chọn đó phải giải nén
// bộ winCodeSign có symlink macOS -> trên Windows thường lỗi "Cannot create symbolic link" khi không bật
// Developer Mode / không chạy quyền Admin, làm hỏng cả bản build. Bước này lỗi thì chỉ cảnh báo, không dừng build.
//
// GlassAgent.exe phải giống hệt nhau giữa các bản: Windows (SmartScreen, Attack surface reduction) chấm độ
// tin cậy theo từng tệp, tệp nào mới tinh thì bị chặn. electron-builder ghi mã băm của app.asar vào tệp .exe nên
// mỗi bản ra một tệp khác; ở đây dựng lại từ electron.exe gốc rồi chỉ gắn những giá trị cố định. Mã băm đó chỉ
// được Electron kiểm khi bật fuse EnableEmbeddedAsarIntegrityValidation, app này không bật.
const path = require('path');
const fs = require('fs');

/** electron.exe gốc trong node_modules, đúng bản đang đóng gói. Không có thì trả về null. */
function pristineExe(projectDir, version) {
  const dist = path.join(projectDir, 'node_modules', 'electron', 'dist');
  const exe = path.join(dist, 'electron.exe');
  try {
    const have = fs.readFileSync(path.join(dist, 'version'), 'utf-8').trim().replace(/^v/, '');
    return have === version && fs.existsSync(exe) ? exe : null;
  } catch (_) {
    return null;
  }
}

function brand(version, icon, exeName) {
  const numericVersion = version.split('-')[0]; // Windows chỉ nhận số (1.3.7), bỏ hậu tố -beta
  return {
    icon,
    'file-version': numericVersion,
    'product-version': numericVersion,
    'version-string': {
      ProductName: 'GlassAgent',
      FileDescription: 'GlassAgent Workspace v1.3.7 beta',
      ProductVersion: '1.3.7 beta',
      CompanyName: 'GlassAgent',
      OriginalFilename: exeName,
      LegalCopyright: '© 2026 GlassAgent', // cố định, không lấy năm hiện tại
    },
  };
}

exports.pristineExe = pristineExe;
exports.brand = brand;

exports.default = async function afterPack(context) {
  if (context.electronPlatformName !== 'win32') return;
  const exeName = `${context.packager.appInfo.productFilename}.exe`;
  const exePath = path.join(context.appOutDir, exeName);
  const iconPath = path.join(__dirname, 'icon.ico');
  if (!fs.existsSync(exePath) || !fs.existsSync(iconPath)) return;
  if (process.platform !== 'win32') {
    console.log('  • afterPack: bỏ qua gắn icon (chỉ chạy khi build trên Windows)');
    return;
  }
  try {
    const rcedit = require('rcedit');
    const source = pristineExe(context.packager.projectDir, context.packager.info.framework.version);
    if (source) fs.copyFileSync(source, exePath);
    else console.warn('  • afterPack: không thấy electron.exe gốc, tệp .exe sẽ khác các bản trước.');
    await rcedit(exePath, brand(context.packager.appInfo.version, iconPath, exeName));
    console.log(`  • afterPack: đã gắn icon cho ${exeName}`);
  } catch (err) {
    console.warn(`  • afterPack: không gắn được icon (${err.message}). Bản cài vẫn được tạo bình thường.`);
  }
};
