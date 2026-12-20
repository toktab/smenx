import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";
import basicSsl from "@vitejs/plugin-basic-ssl";

// "npm run phone" (or "Start SmenX for phone.bat"): HTTPS and open to the home network, so a phone on the
// same Wi-Fi can open the Test call page (phone browsers allow the microphone only over https).
export default defineConfig(({ mode }) => {
  const phone = mode === "phone";
  return {
    plugins: [react(), tailwindcss(), ...(phone ? [basicSsl({ name: "smenx" })] : [])],
    server: {
      port: 5173,
      strictPort: true,
      host: phone ? true : "localhost",
      proxy: {
        "/api": { target: "http://127.0.0.1:8000", changeOrigin: false },
      },
    },
  };
});
