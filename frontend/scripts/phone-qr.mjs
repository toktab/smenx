// Prints a QR code for the Test call page, so a phone can open it with its camera (start.ps1 -Phone).
// Usage: node scripts/phone-qr.mjs https://192.168.1.5:5173/test
import qrcode from "qrcode-terminal";

const url = process.argv[2];
if (!url) process.exit(0);
qrcode.generate(url, { small: true }, (code) => console.log(code));
