import tailwindcss from "@tailwindcss/vite";
import { defineConfig } from "astro/config";

export default defineConfig({
  site: "https://bot.alfrd.foo",
  vite: { plugins: [tailwindcss()] },
});
