import type { Config } from "tailwindcss";

export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        gray: {
          50: "#f2f4f5",
          100: "#e9eeef",
          200: "#dce4e4",
          300: "#c6cfd0",
          400: "#6e7478",
          500: "#585d61",
          600: "#484c50",
          700: "#393d40",
          800: "#2d3032",
          900: "#232323",
        },
        brand: {
          50: "#f0f0fb",
          100: "#e3e3f7",
          400: "#8d91e6",
          500: "#5054aa",
          600: "#232323",
          700: "#383b3b",
        },
      },
    },
  },
  plugins: [],
} satisfies Config;
