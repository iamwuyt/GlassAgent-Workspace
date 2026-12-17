// Gắn icon + thông tin phiên bản cho GlassAgent.exe sau khi đóng gói.
// Dùng rcedit (npm) thay cho signAndEditExecutable=true của electron-builder, vì tuỳ chọn đó phải giải nén
// bộ winCodeSign có symlink macOS -> trên Windows thường lỗi "Cannot create symbolic link" khi không bật
// Developer Mode / không chạy quyền Admin, làm hỏng cả bản build. Bước này lỗi thì chỉ cảnh báo, không dừng build.
const path = require('path');
const fs = require('fs');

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
    const version = context.packager.appInfo.version;
    const numericVersion = version.split('-')[0]; // Windows chỉ nhận số (1.3.7), bỏ hậu tố -beta
    await rcedit(exePath, {
      icon: iconPath,
      'file-version': numericVersion,
      'product-version': numericVersion,
      'version-string': {
        ProductName: 'GlassAgent',
        FileDescription: 'GlassAgent Workspace v1.3.7 beta',
        ProductVersion: '1.3.7 beta',
        CompanyName: 'GlassAgent',
        OriginalFilename: exeName,
        LegalCopyright: `© ${new Date().getFullYear()} GlassAgent`,
      },
    });
    console.log(`  • afterPack: đã gắn icon cho ${exeName}`);
  } catch (err) {
    console.warn(`  • afterPack: không gắn được icon (${err.message}). Bản cài vẫn được tạo bình thường.`);
  }
};
